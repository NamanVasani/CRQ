"""S7-T1: accounts. Sign up, log in, argon2 fingerprints, secure cookies, CSRF, rate limits, and
logged-out users rejected by every page, API call and the WebSocket.

Requests go straight into the app object (tests/asgi_client.py): no network, no port.
"""
import re

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth import accounts, ratelimit
from app.auth.middleware import PUBLIC_PATHS
from app.db.models import User, UserSession
from app.main import app
from tests.asgi_client import Client

EMAIL, PASSWORD = "owner@example.in", "correct horse battery"


@pytest.fixture
def client(stored_db):
    return Client(app)


@pytest.fixture
def logged_in(client):
    assert client.signup(EMAIL, PASSWORD).status == 201
    return client


def every_route():
    """(method, path with example values) for every route of the app: the API list plus the pages."""
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            yield method.upper(), re.sub(r"\{[^}]+\}", "1", path)
    for page in ("/", "/docs", "/openapi.json", "/redoc"):
        yield "GET", page


def test_auth_password_is_stored_only_as_an_argon2_fingerprint(logged_in, stored_db):
    with Session(stored_db) as db:
        user = db.scalar(select(User))
        assert user.email == EMAIL
        assert user.password_hash.startswith("$argon2id$") and PASSWORD not in user.password_hash
        stored = db.execute(text("SELECT * FROM users")).all()
    assert all(PASSWORD not in str(value) for row in stored for value in row)


def test_auth_session_cookie_is_never_stored_only_its_fingerprint(logged_in, stored_db):
    token = logged_in.cookies["crq_session"]
    with Session(stored_db) as db:
        row = db.scalar(select(UserSession))
    assert row.token_hash == accounts.token_hash(token) and row.token_hash != token


def test_auth_cookies_are_httponly_and_samesite_strict(client):
    response = client.signup(EMAIL, PASSWORD)
    cookies = [value for key, value in response.headers if key == "set-cookie"]
    session = next(c for c in cookies if c.startswith("crq_session="))
    csrf = next(c for c in cookies if c.startswith("crq_csrf="))
    assert "HttpOnly" in session and "SameSite=strict" in session and "Secure" not in session
    assert "HttpOnly" not in csrf and "SameSite=strict" in csrf   # the page script must read it


def test_auth_cookies_are_secure_over_https(stored_db):
    response = Client(app, scheme="https").signup(EMAIL, PASSWORD)
    assert all("Secure" in value for key, value in response.headers if key == "set-cookie")


def test_auth_first_account_can_sign_up_then_signup_is_closed(client, monkeypatch):
    assert client.get("/api/auth/status").json() == {"signup_open": True}
    assert client.signup(EMAIL, PASSWORD).status == 201
    other = Client(app)
    assert other.get("/api/auth/status").json() == {"signup_open": False}
    refused = other.signup("someone@example.in", "another long password")
    assert refused.status == 403 and "closed" in refused.json()["errors"][0]
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    assert other.signup("someone@example.in", "another long password").status == 201


def test_auth_signup_checks_email_and_password(client):
    response = client.signup("not-an-email", "short")
    assert response.status == 422
    assert response.json()["errors"] == ["enter a valid e-mail address", "password must be 10 to 256 characters long"]
    assert client.signup(EMAIL, EMAIL).json()["errors"] == ["password must not be your e-mail address"]


def test_auth_login_logout_and_same_message_for_unknown_email(logged_in):
    other = Client(app)
    wrong_password = other.login(EMAIL, "wrong password!!")
    unknown_email = other.login("nobody@example.in", PASSWORD)
    assert wrong_password.status == unknown_email.status == 401
    assert wrong_password.json() == unknown_email.json() == {"ok": False, "errors": ["e-mail or password is wrong"]}
    assert other.login(EMAIL.upper(), PASSWORD).status == 200   # e-mail is not case sensitive
    me = other.get("/api/auth/me").json()
    assert me["email"] == EMAIL and me["org"]["role"] == "owner"
    old_cookie = other.cookies["crq_session"]
    assert other.post("/api/auth/logout").status == 200
    assert "crq_session" not in other.cookies
    other.cookies["crq_session"] = old_cookie   # a copied old cookie no longer works
    assert other.get("/api/dashboard").status == 401


def test_auth_logged_out_users_are_rejected_by_every_route(client):
    checked = 0
    for method, path in every_route():
        response = client.request(method, path, json={} if method != "GET" else None)
        if path in PUBLIC_PATHS:
            assert response.status != 303 and b"log in first" not in response.body, (method, path)
            continue
        if method == "GET" and not path.startswith(("/api/", "/health")):
            assert response.status == 303 and response.header("location") == "/login", (method, path)
        else:
            assert response.status == 401, (method, path, response.status)
        checked += 1
    assert checked >= 40


def test_auth_logged_out_websocket_is_closed(client):
    assert client.websocket() == [{"type": "websocket.close", "code": 4401}]


def test_auth_logged_in_websocket_gets_the_dashboard(logged_in):
    messages = logged_in.websocket(headers={"origin": "http://127.0.0.1:8002"})
    assert messages[0]["type"] == "websocket.accept"
    assert '"aggregate_ale"' in messages[1]["text"]


def test_auth_public_paths_still_work(client):
    assert client.get("/login").status == 200
    assert client.get("/health/live").status == 200
    assert client.get("/static/js/auth.js").status == 200
    assert client.get("/health/feeds").status == 401   # data status needs a login


def test_auth_logged_in_user_can_use_the_app(logged_in):
    assert logged_in.get("/").status == 200
    assert logged_in.get("/api/dashboard").json()["assets"]


def test_auth_changes_need_the_csrf_token(logged_in):
    body = {"answers": {"mfa": True}}
    assert logged_in.put("/api/risk/controls", json=body, csrf=False).status == 403
    assert logged_in.put("/api/risk/controls", json=body, headers={"x-csrf-token": "guess"}).status == 403
    assert logged_in.put("/api/risk/controls", json=body).status == 200


def test_auth_requests_from_another_website_are_refused(logged_in):
    evil = {"origin": "https://evil.example"}
    assert logged_in.put("/api/risk/controls", json={"answers": {}}, headers=evil).status == 403
    assert logged_in.websocket(headers=evil)[0]["type"] == "websocket.close"
    assert logged_in.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD}, headers=evil).status == 403


def test_auth_unknown_host_is_refused(logged_in, monkeypatch):
    rebinding = Client(app, host="evil.example:8002")
    rebinding.cookies = dict(logged_in.cookies)
    assert rebinding.get("/api/dashboard").status == 400
    monkeypatch.setenv("CRQ_ALLOWED_HOSTS", "crq.office.lan")
    assert Client(app, host="crq.office.lan:8002").get("/health/live").status == 200


def test_auth_login_and_signup_accept_only_json(client):
    """A plain HTML form on another website can't send JSON, so it can't sign up or log in (login CSRF)."""
    form = {"content-type": "application/x-www-form-urlencoded"}
    body = b"email=owner%40example.in&password=correct+horse+battery"
    assert client.post("/api/auth/signup", body=body, headers=form).status in (415, 422)
    assert client.post("/api/auth/login", body=body, headers=form).status in (415, 422)
    assert "crq_session" not in client.cookies


def test_auth_login_rate_limit_stops_password_guessing(logged_in):
    guesser = Client(app)
    for _ in range(ratelimit.LOGIN_FAILURES_PER_EMAIL):
        assert guesser.login(EMAIL, "wrong password!!").status == 401
    blocked = guesser.login(EMAIL, PASSWORD)   # even the right password waits
    assert blocked.status == 429 and int(blocked.header("retry-after")) > 0
    assert Client(app).login("someone-else@example.in", "wrong password!!").status == 401   # other e-mails are not blocked


def test_auth_rate_limit_per_computer(logged_in):
    guesser = Client(app)
    for number in range(ratelimit.LOGIN_TRIES_PER_IP):
        guesser.login(f"user{number}@example.in", "wrong password!!")
    assert guesser.login(EMAIL, PASSWORD).status == 429


def test_auth_sliding_window_forgets_old_tries():
    clock = [0.0]
    window = ratelimit.SlidingWindow(2, window=60, clock=lambda: clock[0])
    window.add("k")
    window.add("k")
    assert window.wait_seconds("k") == 61
    clock[0] = 30
    assert window.wait_seconds("k") == 31
    clock[0] = 60.5
    assert window.wait_seconds("k") == 0


def test_auth_expired_session_is_rejected(logged_in, stored_db, monkeypatch):
    with Session(stored_db) as db:
        db.execute(text("UPDATE user_sessions SET expires_at = '2000-01-01T00:00:00+00:00'"))
        db.commit()
    assert logged_in.get("/api/dashboard").status == 401
    with Session(stored_db) as db:
        assert db.scalar(select(UserSession)) is None   # cleaned up


def test_auth_security_headers(logged_in):
    response = logged_in.get("/")
    assert response.header("x-frame-options") == "DENY"
    assert response.header("x-content-type-options") == "nosniff"
    policy = response.header("content-security-policy")
    assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy and "script-src 'self'" in policy


def test_auth_broken_cookie_header_counts_as_logged_out(client):
    assert client.get("/api/dashboard", headers={"cookie": 'crq_session="\\x00'}).status == 401


def test_auth_login_form_never_puts_the_password_in_a_url():
    """The form posts (never GET), and its buttons only work once login.js has loaded (S7-T4 flaky-test finding)."""
    from app.config import WEB_DIR
    page = (WEB_DIR / "login.html").read_text()
    assert 'method="post"' in page and 'id="login-button" class="button button-primary" disabled' in page
