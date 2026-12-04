"""R1-B in a hidden browser: a real first run is empty, and sign-up asks about the business.

The app runs on a temporary EMPTY database (empty_db: no demo company) and a free port chosen by the computer
(port 0, allowed for isolated tests; the real app always uses 8002). No internet is used.
"""
import re
import socket
import threading
import time
import urllib.request

import pytest
import uvicorn

import app.api.live as live

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect


@pytest.fixture
def server(empty_db, monkeypatch):
    monkeypatch.setattr(live, "engine", empty_db)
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
def browser_page():
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser.new_page()
        browser.close()


def test_r1b_signup_asks_about_the_business_and_starts_empty(server, browser_page):
    page = browser_page
    page.goto(server + "/login")
    expect(page.locator("#signup-business")).to_be_visible()   # the first account: the business questions are shown
    page.fill("[name=email]", "owner@example.in")
    page.fill("[name=password]", "a long enough password")
    page.locator("#signup-button").click()   # no business name yet: asked for in plain words, nothing created
    expect(page.locator("#login-message")).to_contain_text("business name")
    page.fill("[name=business_name]", "Sharma & Associates")
    page.select_option("[name=sector]", "ca")
    page.fill("[name=employees]", "6")
    page.fill("[name=turnover_inr]", "2,00,00,000")
    page.locator("#signup-button").click()
    page.wait_for_url(server + "/")
    expect(page.locator("#dash-greeting")).to_contain_text("Sharma & Associates")
    expect(page.locator("#dash-greeting")).not_to_contain_text("Evergreen")
    # an empty first run: no systems, and "Tell CRQ about your business" is NOT ticked
    expect(page.locator("#checklist li[data-step=assets] .step-state")).to_have_text("To do")
    expect(page.locator("#checklist-progress")).to_have_text(re.compile(r"^0 of \d+ steps done$"))
    expect(page.locator("#dash-share")).to_contain_text("% of your yearly turnover")   # the exact ₹2 crore is used
    expect(page.locator("#dash-rule")).to_contain_text("about ₹2 crore, your figure")
    expect(page.locator("#dash-badyear")).to_contain_text("average ≈")
    page.click("#modules-nav a[data-module-link=business]")
    expect(page.locator("#biz-count")).to_have_text("(0)")
    expect(page.locator("#biz-rows")).to_contain_text("Nothing here yet")
    page.click("#modules-nav a[data-module-link=settings]")
    form = page.locator("#profile-form")
    expect(form.get_by_label("Business name")).to_have_value("Sharma & Associates")
    expect(form.get_by_label("Kind of business")).to_have_value("ca")
    expect(form.get_by_label("Number of people")).to_have_value("6")
    expect(form.get_by_label("Yearly turnover in ₹")).to_have_value("2,00,00,000")


def test_r1b_wizard_presets_sizes_and_skips_versions_for_custom_software(server, browser_page):
    page = browser_page
    page.goto(server + "/login")
    page.fill("[name=email]", "clinic@example.in")
    page.fill("[name=password]", "a long enough password")
    page.fill("[name=business_name]", "CityCare Clinic")
    page.select_option("[name=sector]", "clinic")
    page.fill("[name=employees]", "25")
    page.check("[name=turnover_secret]")   # prefer not to say
    page.fill("[name=turnover_inr]", "8,00,00,000")
    page.locator("#signup-button").click()
    page.wait_for_url(server + "/")
    expect(page.locator("#dash-share")).to_contain_text("typical small business")   # the turnover was not sent
    page.click("#modules-nav a[data-module-link=business]")
    page.locator("#biz-start").click()
    page.get_by_label("10,000 to 1 lakh").check()
    while not page.locator("[data-step=clinic_software]").is_visible():
        page.locator("#biz-next").click()
    page.locator("[data-step=clinic_software]").get_by_label("Custom software made for us").check()
    expect(page.locator("[data-step=clinic_software] input[name=loss-clinic_software][value=large]")).to_be_checked()
    while not page.locator("[data-step=nas]").is_visible():
        page.locator("#biz-next").click()
    expect(page.locator("[data-step=nas]")).to_contain_text("I4C")
    page.locator("#biz-finish").click()
    expect(page.locator("#biz-result")).to_contain_text("Patient system")
    row = page.locator("#biz-rows tr", has_text="Patient system")
    expect(row).to_contain_text("Large")
    expect(row.locator(".status")).not_to_have_text("Add version")
