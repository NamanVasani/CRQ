"""FIX-M3: Alerts & Reports, Settings, sign-up / login and the app shell work for a real owner.

- the insurer / bank report is its own page: profile, controls yes/no, software status, incidents, prepared-by line,
  and "Not answered" with a link for every missing answer;
- "Delete my account" really deletes (on a temporary database only): the org's data, its people who are in no other
  org, the saved checks; the audit log keeps one entry; the browser is logged out;
- alerts say honestly what CRQ watches, and the e-mail / Telegram card only appears when this CRQ can send;
- in a hidden browser: menu badge, plain header, insurer questions, delete flow and no dead buttons.
"""
import json

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import Assessment, Asset, AuditEntry, Membership, Org, RiskSetting, User
from app.main import app
from app.services import delivery
from tests.asgi_client import Client
from tests.test_r1b_browser import browser_page, server  # noqa: F401  (fixtures)

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect

OWNER, PASSWORD = "owner@example.in", "a long enough password"
BUSINESS = {"business_name": "Sharma Traders", "sector": "retail", "employees": 8}


def owner_client():
    client = Client(app)
    assert client.post("/api/auth/signup", json={"email": OWNER, "password": PASSWORD, **BUSINESS}).status == 201
    return client


# ---------- insurer / bank report ----------
def test_insurer_report_is_a_separate_report_with_not_answered_links(empty_db):
    client = owner_client()
    page = client.get("/summary?for=insurer").body.decode()
    owner = client.get("/summary").body.decode()
    assert "Security report for your insurer or bank" in page and "Am I safe?" not in page
    assert "Am I safe?" in owner and "Security controls" not in owner
    for words in ("Business profile", "Retail / trading / distribution", "Security controls", "Software status",
                  "Past cyber incidents", "Prepared by: owner@example.in", "Signature"):
        assert words in page
    for control in ("offline", "2-step login (MFA)", "patches", "EDR", "training", "incident response plan",
                    "outside IT vendors", "bank details confirmed by phone"):
        assert control in page
    assert page.count("Not answered") >= 12 and 'href="/#habits"' in page and 'href="/#insurer-questions"' in page
    assert 'href="/#profile-card"' in page   # turnover and records not given yet


def test_insurer_report_uses_the_answers(stored_db):
    client = Client(app)
    client.post("/api/auth/signup", json={"email": OWNER, "password": PASSWORD})
    assert client.put("/api/v2/habits", json={"answers": {"mfa": True, "offline_backups": False, "edr": "unsure"}}).json()["ok"]
    saved = client.put("/api/v2/insurer", json={"remote_access": True, "payment_checks": False, "incidents": True,
                                                 "incidents_note": "2024: ransomware on one laptop"}).json()
    assert saved["ok"] and saved["answers"]["remote_access"] is True
    assert client.put("/api/v2/profile", json={"records_band": "1k_10k", "turnover_inr": "3,00,00,000"}).json()["ok"]
    page = client.get("/summary?for=insurer").body.decode()
    row = lambda label: page.split(label, 1)[1].split("</tr>", 1)[0]   # noqa: E731
    assert "Yes" in row("2-step login (MFA)") and "No" in row("offline (not connected")
    assert "Not sure" in row("Antivirus") and "Yes" in row("outside IT vendors") and "No" in row("confirmed by phone")
    assert "1,000 to 10,000" in page and "₹3 crore" in page
    assert "ransomware on one laptop" in page
    assert "program(s) on" in page and "out of support" in page   # the demo company's software summary
    bad = client.put("/api/v2/insurer", json={"incidents": "maybe"})
    assert bad.status == 422


# ---------- alerts ----------
def test_alerts_say_what_is_watched_and_which_channels_can_send(stored_db, monkeypatch):
    client = Client(app)
    client.post("/api/auth/signup", json={"email": OWNER, "password": PASSWORD})
    data = client.get("/api/v2/alerts").json()
    assert data["watching"]["programs"] >= data["watching"]["watched"] > 0
    assert data["channels_ready"] == {"telegram": False, "email": False} and data["new"] == 0
    monkeypatch.setattr(delivery, "configured", lambda: {"telegram": False, "email": True})
    assert client.get("/api/v2/alerts").json()["channels_ready"]["email"] is True


# ---------- delete my account (temporary databases only) ----------
def test_delete_account_erases_the_business_and_its_only_people(stored_db):
    owner = owner_client()   # the first account: owner of org 1 (the demo company)
    owner.post("/api/assessments", json={})   # a frozen saved check
    invite = owner.post("/api/orgs/current/invites", json={"role": "viewer"}).json()["code"]
    viewer = Client(app)
    assert viewer.post("/api/auth/signup", json={"email": "viewer@example.in", "password": PASSWORD, "invite": invite}).status == 201
    own_org = viewer.post("/api/orgs", json={"name": "Viewer's own shop"}).json()["org"]["id"]   # also in another org
    with Session(stored_db) as db:
        assert db.scalar(select(func.count()).select_from(Asset).where(Asset.org_id == 1))
        assert db.scalar(select(func.count()).select_from(Assessment).where(Assessment.org_id == 1))

    assert viewer.post("/api/orgs/switch", json={"org_id": 1}).json()["ok"]
    assert viewer.post("/api/v2/account/delete", json={"business_name": "Sharma Traders"}).status == 403   # viewers can't
    wrong = owner.post("/api/v2/account/delete", json={"business_name": "Sharma"})
    assert wrong.status == 422 and "Sharma Traders" in wrong.json()["errors"][0]
    done = owner.post("/api/v2/account/delete", json={"business_name": "  sharma traders "})
    assert done.status == 200 and done.json() == {"ok": True, "users_deleted": 1, "users_kept": 1}
    assert "crq_session=" in done.header("set-cookie")   # the cookie is cleared

    with Session(stored_db) as db:
        for model in (Asset, Assessment, RiskSetting):
            assert not db.scalar(select(func.count()).select_from(model).where(model.org_id == 1)), model
        assert not db.scalar(select(func.count()).select_from(Membership).where(Membership.org_id == 1))
        assert db.scalar(select(User).where(User.email == OWNER)) is None
        assert db.scalar(select(User).where(User.email == "viewer@example.in")) is not None   # still in their own org
        assert db.get(Org, own_org) is not None and db.get(Org, 1).name == "My business"
        entry = db.scalar(select(AuditEntry).where(AuditEntry.action == "account.delete"))
        assert entry.org_id == 1 and json.loads(entry.detail)["by"] == OWNER
        # the frozen-snapshot guard is back after the deletion
        assert db.execute(text("SELECT count(*) FROM sqlite_master WHERE name = 'assessments_no_delete'")).scalar() == 1
    assert owner.login(OWNER, PASSWORD).status == 401   # the account is gone
    assert Client(app).signup("new@example.in", PASSWORD).status == 403   # someone is still here: sign-up stays closed


def test_delete_a_second_business_keeps_the_first(empty_db, monkeypatch):
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    first = owner_client()
    second = Client(app)
    second.post("/api/auth/signup", json={"email": "two@example.in", "password": PASSWORD, "business_name": "Patel Clinic"})
    assert second.post("/api/v2/account/delete", json={"business_name": "Patel Clinic"}).json()["ok"]
    with Session(empty_db) as db:
        assert db.scalar(select(func.count()).select_from(Org)) == 1
    assert first.get("/api/v2/summary").json()["company"] == "Sharma Traders"


# ---------- in a browser ----------
def test_browser_shell_alerts_reports_and_settings(server, browser_page):  # noqa: F811
    page = browser_page
    page.goto(server + "/login")
    expect(page.locator("#invite-row")).to_be_hidden()
    page.fill("[name=email]", OWNER)
    page.fill("[name=password]", PASSWORD)
    page.fill("[name=business_name]", "Sharma Traders")
    page.locator("#signup-button").click()
    page.wait_for_url(server + "/")
    header = page.locator(".topbar")
    expect(header).to_contain_text("Log out")
    for gone in ("Summary", "Cyber risk quantification", "owner"):
        assert gone not in header.inner_text().replace(OWNER, "")
    page.locator("[data-module-link=alerts]").click()
    expect(page).to_have_title("Alerts & Reports · CRQ")
    expect(page.locator("[data-module-link=alerts]")).to_have_attribute("aria-current", "page")
    expect(page.locator("#plain-alert-list")).to_contain_text("Add your software in My Business")
    expect(page.locator("#plain-alert-channels")).to_be_hidden()   # nothing can send: no misleading promise
    expect(page.locator("#nav-alert-badge")).to_be_hidden()
    page.locator("#insurer-form input[name=incidents][value=no]").check()
    page.locator("#insurer-form button[type=submit]").click()
    expect(page.locator("#insurer-message")).to_contain_text("Saved")
    page.goto(server + "/summary?for=insurer")
    expect(page.locator("main")).to_contain_text("No cyber incident in the last 3 years")
    page.goto(server + "/#settings")
    expect(page).to_have_title("Settings · CRQ")
    expect(page.locator("#alert-channels-card")).to_be_hidden()
    page.select_option("#profile-records", "under_1k")
    page.locator("#profile-form button[type=submit]").click()
    expect(page.locator("#profile-message")).to_contain_text("Saved")
    page.locator("#advanced-toggle").check()
    expect(page.locator("#advanced-message")).to_contain_text("On")
    page.locator("#advanced-toggle").uncheck()
    page.locator("#delete-account").click()
    page.fill("#delete-form [name=business_name]", "Sharma")
    expect(page.locator("#delete-confirm")).to_be_disabled()
    page.fill("#delete-form [name=business_name]", "Sharma Traders")
    page.locator("#delete-confirm").click()
    page.wait_for_url("**/login?deleted=1")
    expect(page.locator("#login-message")).to_contain_text("deleted")


def test_browser_phone_settings_fit(server, browser_page):  # noqa: F811
    page = browser_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(server + "/login")
    page.fill("[name=email]", OWNER)
    page.fill("[name=password]", PASSWORD)
    page.fill("[name=business_name]", "Sharma Traders")
    page.locator("#signup-button").click()
    page.wait_for_url(server + "/")
    for module in ("alerts", "settings"):
        page.goto(f"{server}/#{module}")
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
    expect(page.locator("#logout")).to_be_visible()
