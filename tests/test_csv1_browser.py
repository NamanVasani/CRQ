"""CSV-1 in a hidden browser: the owner's real 50-row file imports completely, with live steps and a preview.

The app runs on a temporary EMPTY database and a free port chosen by the computer (port 0; the real app always
uses 8002). No internet: threat data comes from the (empty) test feed cache and NVD look-ups are off, as on CI.
Screenshots of each step go to a temporary folder, or to CRQ_EVIDENCE_DIR when set (docs/evidence/CSV/ was made so).
"""
import os
import re
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import uvicorn
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.api.live as live
from app.db.models import Asset
from app.inventory import upload

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect
OWNER_FILE = Path(__file__).parent / "fixtures" / "owner_upload_50.csv"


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
def page(server):
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(error))
        page.goto(server + "/login")
        page.fill("[name=email]", "owner@example.in")
        page.fill("[name=password]", "a long enough password")
        page.fill("[name=business_name]", "Sharma Web Services")
        page.fill("[name=turnover_inr]", "2,00,00,000")
        page.locator("#signup-button").click()
        page.wait_for_url(server + "/")
        page.click("#modules-nav a[data-module-link=business]")
        page.click("#biz-tab-csv")
        yield page
        assert errors == []   # no JavaScript error at any point
        browser.close()


def shots(tmp_path):
    folder = Path(os.environ.get("CRQ_EVIDENCE_DIR") or tmp_path)
    folder.mkdir(parents=True, exist_ok=True)
    return lambda page, name: page.locator("#biz-upload-card").screenshot(path=str(folder / f"CSV-1-{name}.png"))


def test_upload_card_is_clean(page):
    card = page.locator("#biz-upload-card")
    expect(card.locator("a")).to_have_count(1)   # only "Download template"
    expect(card.locator("a")).to_have_text("Download template")
    expect(card.locator(".card-body > p")).to_have_count(1)   # one line of what to do
    expect(card).not_to_contain_text("save nothing")


def test_owner_file_imports_completely_in_the_browser(page, empty_db):
    began = time.time()
    page.set_input_files("#biz-upload-file", str(OWNER_FILE))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-preview-save")).to_have_text("Save 50 systems", timeout=15_000)
    expect(page.locator("#biz-preview-summary")).to_contain_text("50 rows read · 50 systems ready · 0 need a fix")
    expect(page.locator("#biz-version-question input[value=server]")).to_be_checked()   # the version is the server's
    wordpress = page.locator("#biz-preview-rows tr[data-key='2']")   # spreadsheet row 2: WordPress - Web Asset 01
    expect(wordpress.locator(".preview-programs")).to_have_text("WordPress – version not known + Apache HTTP Server (server) 2.4.63")
    low = page.locator("#biz-preview-rows tr[data-key='5']")   # Magento Open Source - Web Asset 04
    expect(low.locator("select[aria-label='How important']")).to_have_value("low")
    expect(low.locator(".preview-loss")).to_contain_text("default for low")
    page.click("#biz-preview-save")
    expect(page.locator("#biz-upload-result")).to_contain_text("Done: 50 systems saved with 100 programs", timeout=15_000)
    expect(page.locator("#biz-upload-steps li.is-done")).to_have_count(8)
    expect(page.locator("#biz-count")).to_have_text("(50)")
    assert time.time() - began < 20
    with Session(empty_db) as db:
        assets = db.scalars(select(Asset)).all()
        assert len(assets) == 50 and sum(len(a.software) for a in assets) == 100
        jenkins = next(a for a in assets if a.name == "Jenkins - Web Asset 25")
        assert sorted((s.product, s.version) for s in jenkins.software) == [("Jenkins", None), ("Jetty", "12.0.16")]
        assert all(a.ale is not None and a.loss_likely_inr for a in assets)


def test_every_step_is_shown_and_photographed(page, monkeypatch, tmp_path):
    shot = shots(tmp_path)
    monkeypatch.setattr(upload, "STEP_PAUSE", 1.5)
    monkeypatch.setattr(upload, "ROW_PAUSE", 0.06)
    shot(page, "0-start")
    page.route("**/api/inventory/uploads?*", lambda route: (time.sleep(1.5), route.continue_()))
    page.set_input_files("#biz-upload-file", str(OWNER_FILE))
    page.click("#biz-upload-go")
    expect(page.locator("li[data-step=upload].is-doing")).to_contain_text("Uploading file…")
    shot(page, "1-uploading")
    expect(page.locator("li[data-step=read].is-doing")).to_contain_text("Reading")
    shot(page, "2-reading")
    expect(page.locator("li[data-step=check].is-doing")).to_contain_text(re.compile(r"Checking rows \(\d+/50\)…"))
    shot(page, "3-checking-rows")
    expect(page.locator("li[data-step=match].is-doing")).to_contain_text("Matching software…")
    shot(page, "4-matching")
    expect(page.locator("#biz-preview-save")).to_be_visible(timeout=15_000)
    shot(page, "5-preview")
    page.click("#biz-preview-save")
    expect(page.locator("li[data-step=problems].is-doing")).to_contain_text("Checking for known problems…")
    shot(page, "6-known-problems")
    expect(page.locator("li[data-step=risk].is-doing")).to_contain_text("Updating your risk…")
    shot(page, "7-updating-risk")
    expect(page.locator("#biz-upload-result")).to_contain_text("Done: 50 systems saved", timeout=15_000)
    shot(page, "8-done")


def test_problems_fix_inline_cancel_and_errors_with_retry(page, monkeypatch, tmp_path, empty_db):
    shot = shots(tmp_path)
    bad = tmp_path / "mixed.csv"
    bad.write_text("System,How important,Internet,Software,Version\nShop site,high,yes,WordPress,6.4.2\n"
                   "Billing PC,urgent,no,TallyPrime,4.1\nOld NAS,low,maybe,,\n")
    page.set_input_files("#biz-upload-file", str(bad))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-preview-summary")).to_contain_text("1 systems ready · 2 need a fix")
    expect(page.locator("#biz-preview-rows tr.has-problem")).to_have_count(2)
    expect(page.locator("#biz-preview-rows")).to_contain_text("it says 'urgent'")
    shot(page, "9-preview-problems")
    billing = page.locator("#biz-preview-rows tr[data-key='3']")   # Billing PC
    billing.locator("select[aria-label='How important']").select_option("critical")
    expect(page.locator("#biz-preview-save")).to_have_text("Save 2 systems")   # fixed inline; Old NAS stays out
    page.click("#biz-preview-save")
    expect(page.locator("#biz-upload-result")).to_contain_text("Done: 2 systems saved")
    expect(page.locator("#biz-upload-result")).to_contain_text("Old NAS")
    with Session(empty_db) as db:
        assert {a.name: a.criticality_tier for a in db.scalars(select(Asset))} == {"Shop site": "high", "Billing PC": "critical"}

    page.click("#biz-upload-another")   # cancel while it runs: nothing saved
    monkeypatch.setattr(upload, "ROW_PAUSE", 0.05)
    page.set_input_files("#biz-upload-file", str(OWNER_FILE))
    page.click("#biz-upload-go")
    expect(page.locator("li[data-step=check].is-doing")).to_be_visible()
    page.click("#biz-upload-cancel")
    expect(page.locator("#biz-upload-result")).to_contain_text("Cancelled. Nothing was saved.")
    monkeypatch.setattr(upload, "ROW_PAUSE", 0.0)

    empty = tmp_path / "empty.csv"   # a clear error with Try again, never a spinner
    empty.write_text("")
    page.set_input_files("#biz-upload-file", str(empty))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-upload-result")).to_contain_text("The file is empty")
    expect(page.locator("#biz-upload-retry")).to_be_visible()
    shot(page, "10-error-retry")

    page.route("**/api/inventory/uploads/*", lambda route: route.abort())   # the server stops answering
    page.get_by_role("button", name="Choose another file").click()
    page.set_input_files("#biz-upload-file", str(OWNER_FILE))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-upload-result")).to_contain_text("Lost contact with CRQ", timeout=15_000)
