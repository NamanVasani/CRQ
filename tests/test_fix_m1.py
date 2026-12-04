"""FIX-M1: My Business works for a real owner: Company -> Software -> Version dropdowns, Other free text, importance
(incl. Low), edit, delete, empty state, phone width; plus sanity checks on the offline software catalog.

The browser tests run the app on a temporary EMPTY database and a free port (port 0, allowed for isolated tests;
the real app always uses 8002). No internet is used.
"""
import json
import re
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import uvicorn

import app.api.live as live
from app.intel import names
from app.inventory import validation
from app.risk import lambda_rule

CATALOG = Path(__file__).parents[1] / "app" / "web" / "static" / "catalog" / "software-catalog.json"
playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect


# ---------- catalog sanity ----------
def products():
    return json.loads(CATALOG.read_text())["products"]


def test_catalog_is_big_well_formed_and_offline():
    items = products()
    assert len(items) >= 200
    pairs = [(i["vendor"].lower(), i["product"].lower()) for i in items]
    assert len(pairs) == len(set(pairs))
    for item in items:
        assert set(item) == {"vendor", "product", "category", "versions", "cpe", "managed"}, item
        assert item["vendor"].strip() and item["product"].strip()
        assert len(item["versions"]) == len(set(item["versions"])) <= 12
        assert item["cpe"] is None or re.fullmatch(r"cpe:2\.3:[aho]:[^:\s]+:[^:\s]+", item["cpe"]), item
        assert not (item["managed"] and item["versions"]), item   # a provider-run service needs no version
    found = {i["product"] for i in items}
    for must in ("Windows 11", "Windows 7", "Windows Server 2022", "macOS", "Ubuntu", "CentOS", "Android", "iOS", "365", "Office",
                 "Gmail", "Zoho Mail", "TallyPrime", "Tally.ERP 9", "Zoho Books", "ERPNext", "Odoo", "SAP Business One",
                 "WordPress", "Drupal", "Joomla!", "Magento Open Source", "Moodle", "Nextcloud Server", "GitLab", "Jenkins",
                 "Grafana", "phpMyAdmin", "Apache HTTP Server", "nginx", "Tomcat", "Node.js", "PHP", "MySQL", "PostgreSQL",
                 "MongoDB", "Redis", "AnyDesk", "TeamViewer", "FortiOS", "SonicOS", "RouterOS", "DiskStation Manager", "QTS",
                 "Quick Heal Total Security", "K7 Total Security", "WhatsApp Business", "Chrome", "Firefox", "7-Zip", "WinRAR",
                 "Clinic/Hospital software (custom)"):
        assert must in found, must


def test_every_catalog_product_resolves_to_the_same_name_crq_checks():
    """What the dropdown saves is what the weakness check understands: same NVD name, same 'managed' flag."""
    for item in products():
        found = names.match(item["vendor"], item["product"])
        assert found is not None, item
        assert found.cpe == item["cpe"] and found.cloud == item["managed"], item
    assert names.match("WordPress", "WordPress").cpe == "cpe:2.3:a:wordpress:wordpress"
    assert names.match("Razorpay", "Payment Gateway").cloud


def test_low_importance_is_allowed():
    assert "low" in validation.TIERS and lambda_rule.BASE_RATE["low"] < lambda_rule.BASE_RATE["medium"]


# ---------- in a browser ----------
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


def signed_up(server, width):
    p = playwright_api.sync_playwright().start()
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(server + "/login")
    page.fill("[name=email]", "owner@example.in")
    page.fill("[name=password]", "a long enough password")
    page.fill("[name=business_name]", "Sharma Traders")
    page.select_option("[name=sector]", index=1)
    page.locator("#signup-button").click()
    page.wait_for_url(server + "/")
    page.click("#modules-nav a[data-module-link=business]")
    return p, browser, page


def pick(form, field, value):
    box = form.locator(f"[name={field}]")
    box.fill(value)
    box.dispatch_event("change")


def test_fix_m1_dropdown_flow_other_edit_delete_and_empty_state(server):
    p, browser, page = signed_up(server, 1280)
    try:
        # empty state: one clear action that opens the form
        expect(page.locator("#biz-count")).to_have_text("(0)")
        expect(page.locator("#biz-list-card .biz-more")).to_be_hidden()   # nothing to download yet
        page.get_by_role("button", name="Add your first system").click()
        expect(page.locator("#biz-manual-card")).to_be_visible()
        form = page.locator("#biz-manual")
        expect(form.get_by_label("System name")).to_be_focused()
        # WordPress 6.4 from the dropdowns
        form.get_by_label("System name").fill("Office website")
        pick(form, "vendor", "WordPress")
        expect(page.locator("#biz-product-list option[value=WordPress]")).to_have_count(1)
        pick(form, "product", "WordPress")
        expect(page.locator("#biz-version-list option[value='6.4']")).to_have_count(1)
        expect(page.locator("#biz-version-list option[value=\"I don't know\"]")).to_have_count(1)
        expect(form.get_by_label("What kind of system?")).to_have_value("Website / web app")
        expect(page.locator("#biz-pick-note")).to_contain_text("CRQ checks this")
        form.get_by_label("Version").fill("6.4")
        form.get_by_label("How important is it?").select_option("low")
        form.get_by_role("button", name="Save", exact=True).click()
        expect(page.locator("#biz-manual-result")).to_contain_text("Added Office website ✓")
        row = page.locator("#biz-rows tr", has_text="Office website")
        expect(row).to_contain_text("WordPress")
        expect(row).to_contain_text("6.4")
        expect(row.locator(".status")).not_to_have_text(re.compile("Version needed|Up to date"))
        # Other / not in list: free text, saved as typed
        page.locator("#biz-tab-manual").click()
        form.get_by_label("System name").fill("Billing PC")
        pick(form, "vendor", "Other / not in list")
        expect(form.get_by_label("Company")).to_have_value("")
        form.get_by_label("Company").fill("Ramesh Softwares")
        pick(form, "product", "Billing Pro")
        expect(page.locator("#biz-pick-note")).to_contain_text("Not in our list")
        form.get_by_label("Version").fill("I don't know")
        form.get_by_role("button", name="Save", exact=True).click()
        expect(page.locator("#biz-manual-result")).to_contain_text("Added Billing PC ✓")
        row = page.locator("#biz-rows tr", has_text="Billing PC")
        expect(row).to_contain_text("Ramesh Softwares Billing Pro")
        expect(row).to_contain_text("not given")
        expect(row.locator(".status")).to_have_text("Can't check automatically")
        # Edit: the same dropdowns, filled in; the change is saved
        page.locator("#biz-rows tr", has_text="Office website").get_by_role("button", name="Edit Office website").click()
        expect(page.locator("#biz-manual-title")).to_have_text("Edit Office website")
        expect(form.get_by_label("Company")).to_have_value("WordPress")
        expect(form.get_by_label("Version")).to_have_value("6.4")
        expect(form.get_by_label("How important is it?")).to_have_value("low")
        form.get_by_label("Version").fill("6.7")
        form.get_by_label(re.compile("^Large")).check()
        form.get_by_role("button", name="Save changes").click()
        expect(page.locator("#biz-manual-result")).to_contain_text("Saved changes to Office website ✓")
        row = page.locator("#biz-rows tr", has_text="Office website")
        expect(row).to_contain_text("6.7")
        expect(row).to_contain_text("Large")
        # the download link sits in a small menu
        page.locator("#biz-list-card .biz-more summary").click()
        expect(page.locator("#biz-list-card a[href='/api/export/inventory.csv']")).to_have_text("Download list")
        # Delete (after a confirm): gone, with a clear message
        row.get_by_role("button", name="Delete Office website").click()
        expect(page.locator("#biz-list-message")).to_contain_text("Office website deleted ✓")
        expect(page.locator("#biz-rows")).not_to_contain_text("Office website")
        page.locator("#biz-rows tr", has_text="Billing PC").get_by_role("button", name="Delete Billing PC").click()
        expect(page.get_by_role("button", name="Add your first system")).to_be_visible()
    finally:
        browser.close()
        p.stop()


def test_fix_m1_phone_width_nothing_cut_off(server):
    p, browser, page = signed_up(server, 390)
    try:
        page.locator("#biz-tab-manual").click()
        form = page.locator("#biz-manual")
        form.get_by_label("System name").fill("Front desk")
        pick(form, "product", "AnyDesk")
        expect(form.get_by_label("Company")).to_have_value("AnyDesk")   # one match: the company fills itself
        form.get_by_role("button", name="Save", exact=True).click()
        expect(page.locator("#biz-manual-result")).to_contain_text("Added Front desk ✓")
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        status = page.locator("#biz-rows tr", has_text="Front desk").locator(".status")
        box = status.bounding_box()
        assert box and box["x"] + box["width"] <= 390
    finally:
        browser.close()
        p.stop()
