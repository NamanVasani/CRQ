"""S7-T9: two-factor log-in with an authenticator app (TOTP).

Setup with a locally drawn QR code, log-in with password + code, wrong / replayed / drifted codes,
one-time recovery codes, the half-logged-in state opening nothing, rate limits, switching off,
an owner's reset, organisation isolation and the encryption key in .env.

The clock is fixed (twofactor.clock), requests go straight into the app (tests/asgi_client.py):
no network, no port. The .env file is a temporary one (conftest sets CRQ_ENV_FILE).
"""
import re

import pyotp
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth import ratelimit, secretbox, twofactor
from app.auth.middleware import PUBLIC_PATHS
from app.db.models import RecoveryCode, User
from app.main import app
from tests.asgi_client import Client

EMAIL, PASSWORD = "owner@example.in", "correct horse battery"
T0 = 1_800_000_010.0   # a fixed moment (2027), 10 seconds into a 30-second step


@pytest.fixture
def clock(monkeypatch):
    now = [T0]
    monkeypatch.setattr(twofactor, "clock", lambda: now[0])
    return now


@pytest.fixture
def owner(stored_db):
    client = Client(app)
    assert client.signup(EMAIL, PASSWORD).status == 201
    return client


def code(secret, at):
    return pyotp.TOTP(secret).at(at)


def turn_on(client, clock):
    setup = client.post("/api/auth/2fa/setup").json()
    secret = setup["secret"].replace(" ", "")
    response = client.post("/api/auth/2fa/enable", json={"code": code(secret, clock[0])})
    assert response.status == 200, response.json()
    return secret, response.json()["recovery_codes"]


def password_step(email=EMAIL, password=PASSWORD):
    client = Client(app)
    response = client.login(email, password)
    return client, response


def code_step(client, value):
    return client.post("/api/auth/login/2fa", json={"code": value})


def audit_actions(client):
    return [entry["action"] for entry in client.get("/api/audit").json()["entries"]]


def invited(owner_client, role, email):
    invite = owner_client.post("/api/orgs/current/invites", json={"role": role}).json()["code"]
    person = Client(app)
    assert person.post("/api/auth/signup", json={"email": email, "password": PASSWORD, "invite": invite}).status == 201
    return person


def user_id(owner_client, email):
    return next(m["user_id"] for m in owner_client.get("/api/orgs/current/members").json()["members"] if m["email"] == email)


def test_totp_setup_shows_a_local_qr_and_is_on_only_after_a_right_code(owner, clock, stored_db, tmp_path):
    assert owner.get("/api/auth/2fa").json()["enabled"] is False
    setup = owner.post("/api/auth/2fa/setup").json()
    secret = setup["secret"].replace(" ", "")
    assert re.fullmatch(r"[A-Z2-7]{32}", secret)
    assert setup["uri"].startswith("otpauth://totp/CRQ:owner%40example.in?secret=" + secret)
    assert "issuer=CRQ" in setup["uri"]
    assert setup["qr"].startswith("data:image/svg+xml")   # drawn by CRQ itself: no QR website, no internet
    assert owner.get("/api/auth/2fa").json()["enabled"] is False   # not on before a code confirms it

    wrong = owner.post("/api/auth/2fa/enable", json={"code": "000000" if code(secret, T0) != "000000" else "111111"})
    assert wrong.status == 422 and owner.get("/api/auth/2fa").json()["enabled"] is False
    right = owner.post("/api/auth/2fa/enable", json={"code": code(secret, T0)}).json()
    codes = right["recovery_codes"]
    assert len(codes) == len(set(codes)) == 10 and all(re.fullmatch(r"[a-z2-9]{5}-[a-z2-9]{5}", c) for c in codes)
    assert owner.get("/api/auth/2fa").json() == {"ok": True, "enabled": True, "since": owner.get("/api/auth/2fa").json()["since"],
                                                 "recovery_codes_left": 10}
    assert owner.post("/api/auth/2fa/setup").status == 409   # already on
    assert "account.2fa_on" in audit_actions(owner)

    with Session(stored_db) as db:
        user = db.scalar(select(User))
        assert user.totp_secret.startswith("fernet1:") and user.totp_pending is None
        everything = str(db.execute(text("SELECT * FROM users")).all()) + str(db.execute(text("SELECT * FROM recovery_codes")).all())
        hashes = db.scalars(select(RecoveryCode.code_hash)).all()
    assert secret not in everything and all(c.replace("-", "") not in everything for c in codes)
    assert len(hashes) == 10 and all(h.startswith("$argon2id$") for h in hashes)
    env = tmp_path / "test.env"
    assert "CRQ_SECRET_KEY=" in env.read_text() and oct(env.stat().st_mode & 0o777) == "0o600"


def test_totp_half_logged_in_state_opens_no_page_api_or_websocket(owner, clock):
    turn_on(owner, clock)
    half, response = password_step()
    assert response.status == 200 and response.json()["two_factor"] is True
    assert "crq_session" not in half.cookies and "crq_csrf" not in half.cookies and "crq_2fa" in half.cookies
    checked = 0
    for method, path in [(m.upper(), re.sub(r"\{[^}]+\}", "1", p)) for p, ms in app.openapi()["paths"].items() for m in ms] + [("GET", "/")]:
        if path in PUBLIC_PATHS:
            continue
        status = half.request(method, path, json={} if method != "GET" else None).status
        assert status == (303 if path == "/" else 401), (method, path, status)
        checked += 1
    assert checked >= 50
    assert half.websocket() == [{"type": "websocket.close", "code": 4401}]
    # Even the half-logged-in token itself, sent as a session cookie, opens nothing.
    forged = Client(app)
    forged.cookies["crq_session"] = half.cookies["crq_2fa"]
    assert forged.get("/api/dashboard").status == 401
    assert forged.websocket() == [{"type": "websocket.close", "code": 4401}]


def test_totp_login_with_password_then_code(owner, clock):
    secret, _ = turn_on(owner, clock)
    clock[0] += 30   # the next 30-second step: a new code
    client, _ = password_step()
    wrong = code_step(client, "123456" if code(secret, clock[0]) != "123456" else "654321")
    assert wrong.status == 401 and "wrong" in wrong.json()["errors"][0]
    assert client.get("/api/dashboard").status == 401
    ok = code_step(client, code(secret, clock[0]))
    assert ok.status == 200 and ok.json()["email"] == EMAIL
    assert "crq_session" in client.cookies and "crq_2fa" not in client.cookies
    assert client.get("/api/dashboard").json()["assets"]
    actions = audit_actions(client)
    assert "account.2fa_failed" in actions and "account.login" in actions
    assert code_step(Client(app), code(secret, clock[0])).status == 401   # no password step: no way in


def test_totp_a_used_code_is_refused_replay(owner, clock):
    secret, _ = turn_on(owner, clock)
    clock[0] += 30
    used = code(secret, clock[0])
    first, _ = password_step()
    assert code_step(first, used).status == 200
    second, _ = password_step()
    assert code_step(second, used).status == 401             # same code again: refused
    assert code_step(second, code(secret, clock[0] - 30)).status == 401   # an older code too
    clock[0] += 30
    assert code_step(second, code(secret, clock[0])).status == 200


def test_totp_one_step_of_clock_drift_is_allowed(owner, clock):
    secret, _ = turn_on(owner, clock)
    clock[0] += 300
    for offset, allowed in ((-60, False), (60, False), (-30, True)):
        client, _ = password_step()
        assert (code_step(client, code(secret, clock[0] + offset)).status == 200) is allowed, offset
    clock[0] += 300
    client, _ = password_step()
    assert code_step(client, code(secret, clock[0] + 30)).status == 200   # phone 30 s ahead


def test_totp_recovery_code_works_once(owner, clock):
    _, codes = turn_on(owner, clock)
    client, _ = password_step()
    assert code_step(client, codes[3].upper().replace("-", " ")).status == 200   # case and spaces don't matter
    assert client.get("/api/auth/2fa").json()["recovery_codes_left"] == 9
    assert "account.2fa_recovery_used" in audit_actions(client)
    again, _ = password_step()
    assert code_step(again, codes[3]).status == 401
    assert code_step(again, codes[4]).status == 200


def test_totp_wrong_codes_are_rate_limited(owner, clock):
    secret, _ = turn_on(owner, clock)
    clock[0] += 30
    client, _ = password_step()
    wrong = "000000" if code(secret, clock[0]) != "000000" else "111111"
    for _ in range(ratelimit.CODE_FAILURES_PER_USER):
        assert code_step(client, wrong).status == 401
    blocked = code_step(client, code(secret, clock[0]))   # even the right code waits
    assert blocked.status == 429 and int(blocked.header("retry-after")) > 0
    assert audit_actions(owner).count("account.2fa_failed") == ratelimit.CODE_FAILURES_PER_USER


def test_totp_setup_code_guessing_is_rate_limited(owner, clock):
    owner.post("/api/auth/2fa/setup")
    for _ in range(ratelimit.CODE_FAILURES_PER_USER):
        owner.post("/api/auth/2fa/enable", json={"code": "abcdef"})
    assert owner.post("/api/auth/2fa/enable", json={"code": "000000"}).status == 429


def test_totp_half_logged_in_step_expires(owner, clock, stored_db):
    secret, _ = turn_on(owner, clock)
    client, _ = password_step()
    with Session(stored_db) as db:
        db.execute(text("UPDATE user_sessions SET expires_at = '2000-01-01T00:00:00+00:00' WHERE mfa_pending = 1"))
        db.commit()
    clock[0] += 30
    response = code_step(client, code(secret, clock[0]))
    assert response.status == 401 and "password again" in response.json()["errors"][0]


def test_totp_turning_off_needs_password_and_a_current_code(owner, clock, stored_db):
    secret, _ = turn_on(owner, clock)
    clock[0] += 30
    assert owner.post("/api/auth/2fa/disable", json={"password": "wrong password!", "code": code(secret, clock[0])}).status == 403
    assert owner.post("/api/auth/2fa/disable", json={"password": PASSWORD, "code": "abcdef"}).status == 403
    assert owner.get("/api/auth/2fa").json()["enabled"] is True
    ok = owner.post("/api/auth/2fa/disable", json={"password": PASSWORD, "code": code(secret, clock[0])})
    assert ok.status == 200 and owner.get("/api/auth/2fa").json()["enabled"] is False
    assert "account.2fa_off" in audit_actions(owner)
    with Session(stored_db) as db:
        assert db.scalar(select(User.totp_secret)) is None and not db.scalars(select(RecoveryCode)).all()
    client, response = password_step()
    assert response.json() == {"ok": True, "email": EMAIL} and client.get("/api/dashboard").status == 200


def test_totp_owner_resets_a_members_2fa_but_not_their_own(owner, clock):
    analyst = invited(owner, "analyst", "analyst@example.in")
    turn_on(analyst, clock)
    turn_on(owner, clock)
    member = next(m for m in owner.get("/api/orgs/current/members").json()["members"] if m["email"] == "analyst@example.in")
    assert member["two_factor"] is True
    assert analyst.delete(f"/api/orgs/current/members/{user_id(owner, EMAIL)}/2fa").status == 403   # analysts can't
    own = owner.delete(f"/api/orgs/current/members/{user_id(owner, EMAIL)}/2fa")
    assert own.status == 403 and "recovery code" in own.json()["errors"][0]
    reset = owner.delete(f"/api/orgs/current/members/{member['user_id']}/2fa")
    assert reset.status == 200
    entry = owner.get("/api/audit").json()["entries"][0]
    assert entry["action"] == "member.2fa_reset" and entry["target"] == "analyst@example.in" and entry["user"] == EMAIL
    client, response = password_step("analyst@example.in")
    assert "two_factor" not in response.json() and client.get("/api/dashboard").status == 200
    assert owner.get("/api/auth/2fa").json()["enabled"] is True   # the owner's own 2FA is untouched


def test_totp_owner_of_another_org_cannot_reset(owner, clock, monkeypatch):
    analyst = invited(owner, "analyst", "analyst@example.in")
    turn_on(analyst, clock)
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    other = Client(app)
    assert other.signup("other-owner@example.in", "other owner password").status == 201   # owner of a new, empty org
    target = user_id(owner, "analyst@example.in")
    assert other.delete(f"/api/orgs/current/members/{target}/2fa").status == 404
    assert analyst.get("/api/auth/2fa").json()["enabled"] is True
    assert "member.2fa_reset" not in audit_actions(owner) and "account.2fa_on" not in audit_actions(other)


def test_totp_secret_key_from_env_and_lost_key(owner, clock, monkeypatch, tmp_path, stored_db):
    _, codes = turn_on(owner, clock)
    generated = (tmp_path / "test.env").read_text()
    assert secretbox.secret_key() in generated and generated.count("CRQ_SECRET_KEY=") == 1   # made once, then reused
    monkeypatch.setenv("CRQ_SECRET_KEY", "a different key")   # the key was lost or changed
    assert secretbox.decrypt(secretbox.encrypt("x")) == "x"
    with pytest.raises(secretbox.SecretKeyError):
        with Session(stored_db) as db:
            secretbox.decrypt(db.scalar(select(User.totp_secret)))
    clock[0] += 30
    client, _ = password_step()
    assert code_step(client, "123456").status == 401          # app codes can't be checked any more
    assert code_step(client, codes[0]).status == 200          # recovery codes still work (not encrypted)

