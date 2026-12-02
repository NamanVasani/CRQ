"""SEC-T1: regression tests for the security review (docs/evidence/SEC/SEC-T1-review.md).

Requests go straight into the app object (tests/asgi_client.py): no network, no port.
"""
import asyncio
import stat

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import backup
from app.auth import middleware
from app.db.models import UserSession
from app.main import app
from tests.asgi_client import Client
from tests.test_totp import EMAIL, PASSWORD, clock, invited, owner, turn_on, user_id  # noqa: F401 (fixtures)


def raw_request(method, path, chunks, headers=()):
    """Send a body in several pieces (like a chunked upload) and return the status."""
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"",
             "headers": [(b"host", b"127.0.0.1:8002"), (b"content-type", b"application/json"), *headers],
             "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8002), "state": {}}
    messages = [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1} for i, c in enumerate(chunks)]
    sent = []

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return next(m for m in sent if m["type"] == "http.response.start")["status"], len(messages)


# ---------- M1: request size ----------
def test_sec_huge_body_is_refused_before_login_even_on_public_routes(stored_db):
    big = b"x" * (middleware.MAX_BODY_BYTES + 1)
    assert Client(app).post("/api/auth/login", body=big, headers={"content-type": "application/json"}).status == 413


def test_sec_huge_content_length_is_refused_without_reading_the_body(stored_db):
    piece = b"y" * 1000
    status, unread = raw_request("POST", "/api/auth/signup", [piece] * 5,
                                 headers=[(b"content-length", str(10 * middleware.MAX_BODY_BYTES).encode())])
    assert status == 413 and unread == 5


def test_sec_chunked_body_is_cut_off_as_soon_as_it_passes_the_limit(stored_db):
    piece = b"z" * 500_000
    status, unread = raw_request("POST", "/api/auth/login", [piece] * 10)
    assert status == 413 and unread == 5   # stopped after the 5th piece; the rest is never read


def test_sec_normal_requests_still_work(owner):  # noqa: F811
    assert owner.post("/api/inventory/assets", json={"name": "Small", "criticality_tier": "medium"}).status in (201, 422)
    assert owner.get("/api/dashboard").status == 200


# ---------- M2: 2FA reset across organisations ----------
def test_sec_owner_of_another_org_cannot_switch_off_2fa_of_a_shared_member(owner, clock, monkeypatch):  # noqa: F811
    """Org A's owner joins org B (B's owner invited them). B's owner must not switch off A-owner's 2FA."""
    turn_on(owner, clock)
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    other = Client(app)
    assert other.signup("b-owner@example.in", "b owner password").status == 201
    code = other.post("/api/orgs/current/invites", json={"role": "viewer"}).json()["code"]
    assert owner.post("/api/invites/accept", json={"code": code}).status == 200
    target = user_id(other, EMAIL)
    refused = other.delete(f"/api/orgs/current/members/{target}/2fa")
    assert refused.status == 403 and "another organisation" in refused.json()["errors"][0]
    assert owner.get("/api/auth/2fa").json()["enabled"] is True


def test_sec_owner_of_every_org_can_still_reset(owner, clock):  # noqa: F811
    analyst = invited(owner, "analyst", "analyst@example.in")
    turn_on(analyst, clock)
    assert owner.delete(f"/api/orgs/current/members/{user_id(owner, 'analyst@example.in')}/2fa").status == 200


# ---------- M3: changing your own password ----------
def test_sec_change_password_needs_the_current_one_and_ends_every_session(owner, stored_db):  # noqa: F811
    second = Client(app)
    assert second.login(EMAIL, PASSWORD).status == 200
    wrong = owner.post("/api/auth/password", json={"current": "not my password", "new": "a brand new password"})
    assert wrong.status == 403
    short = owner.post("/api/auth/password", json={"current": PASSWORD, "new": "short"})
    assert short.status == 422
    done = owner.post("/api/auth/password", json={"current": PASSWORD, "new": "a brand new password"})
    assert done.status == 200
    assert owner.get("/api/dashboard").status == 200          # this browser got a fresh session
    assert second.get("/api/dashboard").status == 401         # the other browser is logged out
    with Session(stored_db) as db:
        assert db.scalar(select(func.count()).select_from(UserSession)) == 1
    assert Client(app).login(EMAIL, PASSWORD).status == 401
    assert Client(app).login(EMAIL, "a brand new password").status == 200
    assert owner.get("/api/audit").json()["entries"][0]["action"] in ("account.login", "account.password_change")


def test_sec_change_password_needs_login_and_csrf(owner):  # noqa: F811
    assert Client(app).post("/api/auth/password", json={"current": PASSWORD, "new": "x" * 12}).status == 401
    assert owner.post("/api/auth/password", json={"current": PASSWORD, "new": "x" * 12}, csrf=False).status == 403


# ---------- M4: backup files readable by you only ----------
def test_sec_backups_are_readable_by_the_owner_only(stored_db, tmp_path):
    folder = tmp_path / "b"
    meta = backup.create(stored_db.url.database, folder)
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    for path in (folder / meta["file"], backup.manifest_path(folder / meta["file"])):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
