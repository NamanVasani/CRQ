"""SEC-T1: security headers. A strict CSP (no 'unsafe-inline' at all), HSTS only over HTTPS, the same
protection on refusals, and a real browser showing the dashboard with no CSP violation."""
import pytest

from app.main import app
from tests.asgi_client import Client
from tests.test_browser import page, playwright_api, server  # noqa: F401 (fixtures)

EMAIL, PASSWORD = "owner@example.in", "correct horse battery"


@pytest.fixture
def logged_in(stored_db):
    client = Client(app)
    assert client.signup(EMAIL, PASSWORD).status == 201
    return client


def test_sec_csp_has_no_unsafe_inline(logged_in):
    policy = logged_in.get("/").header("content-security-policy")
    assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    assert "style-src 'self'" in policy and "frame-ancestors 'none'" in policy and "object-src 'none'" in policy


def test_sec_hsts_only_over_https(stored_db):
    assert Client(app).get("/login").header("strict-transport-security") is None
    assert "max-age=" in Client(app, scheme="https").get("/login").header("strict-transport-security")


def test_sec_refusals_carry_the_protective_headers(stored_db):
    refused = Client(app).get("/api/dashboard")   # 401, answered by the gate itself
    assert refused.status == 401
    assert refused.header("x-content-type-options") == "nosniff" and refused.header("x-frame-options") == "DENY"
    assert "default-src 'none'" in refused.header("content-security-policy")
    unknown_host = Client(app, host="evil.example").get("/login")
    assert unknown_host.status == 400 and unknown_host.header("x-frame-options") == "DENY"


def test_sec_dashboard_runs_with_no_csp_violation(server, page):  # noqa: F811
    """WF-1: every screen of the app works without inline styles or scripts."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if "Content Security Policy" in message.text else None)
    for name in ("dashboard", "business", "simulation", "actions", "habits", "alerts", "reports", "settings", "howcalc"):
        page.goto(f"{server}/#{name}")
        playwright_api.expect(page.locator(f"#page-{name}")).to_be_visible()
        page.wait_for_load_state("networkidle")
    page.goto(server + "/login")
    page.wait_for_timeout(300)
    assert problems == []
