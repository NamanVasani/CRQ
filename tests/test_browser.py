"""S2-T3: a hidden (headless) browser adds, edits and deletes an asset end to end.

The app runs on a temporary database (stored_db) and a free port chosen by the computer
(port 0, allowed for isolated tests; the real app always uses 8002). No internet is used.
Needs Playwright and its Chromium: .venv/bin/python -m playwright install chromium
"""
import re
import socket
import threading
import time
import urllib.request

import pytest
import uvicorn

import app.api.live as live
from app.auth import accounts, orgs

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")


# WF-1: the wireframe app: 8 menu items, plus How we calculate (reached by links)
MODULES = ("dashboard", "business", "simulation", "actions", "habits", "alerts", "reports", "settings", "howcalc")
BROWSER_EMAIL, BROWSER_PASSWORD = "browser@example.in", "browser test password"


def open_module(page, name):
    """Open one screen: its menu link (or, for How we calculate, its address)."""
    link = page.locator(f"#side a[data-page-link={name}]")
    if link.count():
        if page.locator("#menu-btn").is_visible():   # deep test: phones fold the menu behind ☰
            if "is-open" not in (page.locator("#side").get_attribute("class") or ""):
                page.click("#menu-btn")
            playwright_api.expect(link).to_be_visible()
        link.click()
    else:
        page.goto(f"{page.url.split('#')[0]}#{name}")
    playwright_api.expect(page.locator(f"#page-{name}")).to_be_visible()


@pytest.fixture
def server(stored_db, monkeypatch):
    monkeypatch.setattr(live, "engine", stored_db)
    from sqlalchemy.orm import Session
    with Session(stored_db) as db:   # S7-T1: the dashboard needs a logged-in user
        user, _ = accounts.create_user(db, BROWSER_EMAIL, BROWSER_PASSWORD)
        orgs.place_new_user(db, user)   # S7-T2: the first account owns organisation 1 (the demo data)
    from app.main import app
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    for _ in range(200):
        try:
            urllib.request.urlopen(base + "/health/live", timeout=1)
            break
        except OSError:
            time.sleep(0.05)
    yield base
    server.should_exit = True
    thread.join(timeout=10)
    sock.close()


@pytest.fixture
def page(server):
    """A browser that has logged in through the login page (S7-T1)."""
    with playwright_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as problem:   # browser not downloaded yet
            pytest.skip(f"Chromium for Playwright is missing ({problem.__class__.__name__}); run: python -m playwright install chromium")
        page = browser.new_page()
        page.on("dialog", lambda dialog: dialog.accept())   # "Delete …?" confirmation
        page.goto(server + "/login")
        page.fill("[name=email]", BROWSER_EMAIL)
        page.fill("[name=password]", BROWSER_PASSWORD)
        page.click("#login-button")
        page.wait_for_url(server + "/")
        yield page
        browser.close()


def test_browser_auth_login_shows_user_and_logout_locks_the_dashboard(server, page):
    """S7-T1: the page shows who is logged in; after "Log out" the dashboard sends you to the login page."""
    expect = playwright_api.expect
    page.goto(server)
    expect(page.locator("#user-email")).to_have_text(BROWSER_EMAIL)
    page.click("#logout")
    page.wait_for_url(server + "/login")
    page.goto(server)
    page.wait_for_url(server + "/login")   # logged out: the dashboard redirects
    page.fill("[name=email]", BROWSER_EMAIL)
    page.fill("[name=password]", "not the password")
    page.click("#login-button")
    expect(page.locator("#login-message")).to_have_text("e-mail or password is wrong")


def test_browser_report_prints_to_a4_pdf(server, page, tmp_path):
    """S7-T4: the report opens from the top bar and prints to A4 pages with the "Not assessed" section."""
    expect = playwright_api.expect
    page.goto(server + "/report")   # WF-1: Reports → IT detail report
    for heading in ("1. Summary", "2. Top risks", "3. Fix plan", "4. Not assessed", "5. Assumptions", "6. Data dates"):
        expect(page.locator("h2", has_text=heading)).to_be_visible()
    page.emulate_media(media="print")
    expect(page.locator("#print")).to_be_hidden()   # the button is not printed
    pdf = page.pdf(format="A4", print_background=True)
    assert pdf.startswith(b"%PDF")
    sizes = set(re.findall(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf))
    assert sizes and all(abs(float(w) - 595.9) < 1 and abs(float(h) - 842.9) < 1 for w, h in sizes)   # A4 in points


