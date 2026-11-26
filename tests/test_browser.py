"""S2-T3: a hidden (headless) browser adds, edits and deletes an asset end to end.

The app runs on a temporary database (stored_db) and a free port chosen by the computer
(port 0, allowed for isolated tests; the real app always uses 8002). No internet is used.
Needs Playwright and its Chromium: .venv/bin/python -m playwright install chromium
"""
import socket
import threading
import time
import urllib.request

import pytest
import uvicorn

import app.api.live as live

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")


@pytest.fixture
def server(stored_db, monkeypatch):
    monkeypatch.setattr(live, "engine", stored_db)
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
def page():
    with playwright_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as problem:   # browser not downloaded yet
            pytest.skip(f"Chromium for Playwright is missing ({problem.__class__.__name__}); run: python -m playwright install chromium")
        page = browser.new_page()
        page.on("dialog", lambda dialog: dialog.accept())   # "Delete …?" confirmation
        yield page
        browser.close()


def test_browser_add_edit_delete_asset(server, page):
    expect = playwright_api.expect
    page.goto(server)
    rows = page.locator("#inventory-rows tr")
    expect(rows).to_have_count(11)

    # Add
    page.click("#add-asset")
    form = page.locator("#asset-form")
    form.locator("[name=name]").fill("Reception PC")
    form.locator("[name=asset_type]").fill("desktop")
    form.locator("[name=criticality_tier]").select_option("medium")
    form.locator("[name=loss_low_inr]").fill("50,000")
    form.locator("[name=loss_likely_inr]").fill("1,00,000")
    form.locator("[name=loss_high_inr]").fill("4,00,000")
    software = page.locator("#software-rows .software-row").first
    software.locator("[name=vendor]").fill("Microsoft")
    software.locator("[name=product]").fill("Windows")
    software.locator("[name=version]").fill("11 23H2")
    form.locator("button[type=submit]").click()
    expect(form).to_be_hidden()
    expect(rows).to_have_count(12)
    added = page.locator("#inventory-rows tr", has_text="Reception PC")
    expect(added).to_contain_text("Microsoft Windows 11 23H2")
    expect(added).to_contain_text("₹50,000 · ₹1,00,000 · ₹4,00,000")
    expect(added).to_contain_text("manual")
    expect(page.locator("#asset-count")).to_have_text("12 assets")   # the risk table updated too

    # A wrong edit shows the error and saves nothing
    added.get_by_role("button", name="Edit").click()
    form.locator("[name=loss_low_inr]").fill("9,00,000")
    form.locator("button[type=submit]").click()
    expect(page.locator("#asset-form-messages")).to_contain_text("loss_low (9,00,000) is bigger than loss_high (4,00,000)")

    # Edit
    form.locator("[name=loss_low_inr]").fill("50,000")
    form.locator("[name=name]").fill("Reception PC (front desk)")
    form.locator("button[type=submit]").click()
    expect(form).to_be_hidden()
    expect(page.locator("#inventory-rows")).to_contain_text("Reception PC (front desk)")

    # Delete
    page.locator("#inventory-rows tr", has_text="Reception PC").get_by_role("button", name="Delete").click()
    expect(rows).to_have_count(11)
    expect(page.locator("#inventory-rows")).not_to_contain_text("Reception PC")


def test_browser_questionnaire_adds_self_reported_asset(server, page):
    """S2-T4: answering one question in the browser adds a self-reported asset."""
    expect = playwright_api.expect
    page.goto(server)
    expect(page.locator("#inventory-rows tr")).to_have_count(11)
    expect(page.locator("#quality-coverage")).to_have_text("Coverage 100%")     # S2-T5 panel
    page.locator("#questionnaire summary").click()
    page.locator("select[name=tally]").select_option("prime5")
    page.locator("#questionnaire-form button[type=submit]").click()
    expect(page.locator("#questionnaire-result")).to_contain_text("Added 1 self-reported asset(s): Accounts computer (Tally)")
    row = page.locator("#inventory-rows tr", has_text="Accounts computer (Tally)")
    expect(row).to_contain_text("self-reported")
    expect(row).to_contain_text("Tally Solutions TallyPrime 5")
    expect(row).to_contain_text("no estimate yet")
    # S2-T5: the new asset has no loss estimate, so 11 of 12 assets are complete.
    expect(page.locator("#quality-coverage")).to_have_text("Coverage 92%")
    expect(page.locator("#quality-summary")).to_contain_text("1 asset(s) without a loss estimate")
    expect(page.locator("#quality-todo")).to_contain_text("Accounts computer (Tally): add a loss estimate")
