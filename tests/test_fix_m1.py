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
        assert set(item) - {"eol"} == {"vendor", "product", "category", "versions", "cpe", "managed"}, item
        assert item["vendor"].strip() and item["product"].strip()
        assert len(item["versions"]) == len(set(item["versions"])) <= 40   # H3: the newest patch release of every line is listed too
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




