"""UI-W2: the approved wireframe, part 2: Action Plan, Security Habits (Yes / No / Not sure), Alerts & Reports and
Settings (profile, password dialog, 2-step status, honest delete dialog, all my data). API checks first, then the
browser. The browser fixtures (server, page) come from tests/test_browser.py."""
# ruff: noqa: F811
import json
import os
import re
from datetime import datetime, timedelta, timezone

import app.api.customer as customer_api
import app.api.exports as exports_api
from app.customer import alerts as plain
from tests.fake_request import ANALYST, VIEWER
from tests.test_browser import open_module, page, playwright_api, server  # noqa: F401 (fixtures)

expect = playwright_api.expect


def body(response):
    return response if isinstance(response, dict) else json.loads(response.body)


def shot(page, name, full=True):
    folder = os.getenv("CRQ_EVIDENCE_SHOTS")
    if folder:
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(folder, f"UI-W2-{name}.png"), full_page=full)


# ---------- API ----------
def test_habits_not_sure_counts_as_no_and_is_remembered(stored_db):
    saved = body(customer_api.habits_save(ANALYST, {"answers": {"mfa": "unsure", "logs": True}}))
    rows = {row["key"]: row for row in saved["questions"]}
    assert rows["mfa"]["state"] == "unsure" and rows["mfa"]["answer"] is False
    assert rows["logs"]["state"] == "yes" and saved["score"] == 6 and saved["unsure"] == 1
    assert "Not sure" in saved["rule"]
    again = body(customer_api.habits_save(ANALYST, {"answers": {"mfa": True}}))   # yes forgets "not sure"
    assert {r["key"]: r["state"] for r in again["questions"]}["mfa"] == "yes" and again["unsure"] == 0
    no = body(customer_api.habits_save(ANALYST, {"answers": {"mfa": False}}))
    assert {r["key"]: r["state"] for r in no["questions"]}["mfa"] == "no"
    assert body(customer_api.habits_save(ANALYST, {"answers": {"mfa": "maybe"}}))["ok"] is False


def test_alert_urgency():
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    assert plain.urgency((now - timedelta(days=2)).isoformat(), now) == "Urgent"
    assert plain.urgency((now - timedelta(days=30)).isoformat(), now) == "Soon"
    assert plain.urgency("not a date", now) == "Urgent"   # never hide an alert as "soon" by mistake


def test_export_all_my_data_in_one_file(stored_db):
    response = exports_api.download(VIEWER, "all.json")
    data = json.loads(response.body)
    assert set(data) == {"findings", "results", "inventory"}
    assert "crq-all-my-data.json" in response.headers["content-disposition"]
    assert exports_api.download(VIEWER, "all.csv").status_code == 404


# ---------- browser ----------
def test_ui_w2_action_plan(server, page):
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    open_module(page, "actions")
    cards = page.locator("#action-rows > li")
    expect(cards.first).to_contain_text("Saves / yr")
    total = cards.count()
    expect(page.locator("#action-done-stat")).to_have_text(f"0 / {total}")
    expect(page.locator("#action-risk-now")).to_contain_text("₹")
    first = cards.first
    for label in ("Cost", "Time", "Saves / yr"):
        expect(first.locator(".task-figure", has_text=label)).to_have_count(1)
    details = first.get_by_role("button", name="How to do it")
    expect(details).to_have_attribute("aria-expanded", "false")
    details.click()
    expect(details).to_have_attribute("aria-expanded", "true")
    expect(first.locator(".action-details")).to_be_visible()
    assert first.locator(".task-steps li").count() >= 3   # FIX-M2: simple steps
    page.locator("#action-budget").fill("₹ 50,000")
    page.get_by_role("button", name="Pick the best fixes").click()
    expect(page.locator("#action-budget-result")).to_contain_text("With ₹50,000")
    shot(page, "action-plan")
    page.locator("#action-budget-clear").click()
    cards.first.get_by_role("button", name=re.compile("^Mark done")).click()
    expect(page.locator("#action-done-stat")).to_have_text(f"1 / {total}")
    expect(cards).to_have_count(total - 1)


def test_ui_w2_security_habits(server, page):
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    open_module(page, "habits")
    expect(page.locator("#habits-score")).to_have_text("0 / 100")
    row = page.locator("#habits-list li[data-key=own_accounts]")
    group = row.get_by_role("group")
    expect(group.get_by_role("button")).to_have_text(["Yes", "No", "Not sure"])
    expect(row.locator("button[aria-pressed=true]")).to_have_count(0)   # FIX-M2: not answered yet, nothing pressed
    expect(row).to_contain_text("Not answered yet")
    row.get_by_role("button", name="Yes", exact=True).click()
    expect(page.locator("#habits-score")).to_have_text("6 / 100")   # live score (1 of 16)
    expect(page.locator("#habits-list li[data-key=own_accounts] button[data-answer=yes]")).to_have_attribute("aria-pressed", "true")
    page.locator("#habits-list li[data-key=wifi]").get_by_role("button", name="Not sure").click()
    expect(page.locator("#habits-list li[data-key=wifi] button[data-answer=unsure]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#habits-score")).to_have_text("6 / 100")   # not sure counts as no
    expect(page.locator("#habits-list li[data-key=wifi] .habit-saved")).to_contain_text("✓ Saved")   # FIX-M2: saved before reload
    page.reload()
    open_module(page, "habits")
    expect(page.locator("#habits-list li[data-key=wifi] button[data-answer=unsure]")).to_have_attribute("aria-pressed", "true")
    for button in page.locator("#habits-list li[data-key=wifi] button").all():
        assert button.bounding_box()["height"] >= 44
    shot(page, "security-habits")


def test_ui_w2_alerts_and_reports(server, page):
    from app.services import alerts
    alerts.run_kev_alerts({"CVE-2014-0160": "2022-05-04"})   # baseline
    alerts.run_kev_alerts({"CVE-2014-0160": "2022-05-04", "CVE-2021-44228": "2026-11-29"})
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    open_module(page, "alerts")
    card = page.locator("#plain-alert-list > li")
    expect(card).to_have_count(1)
    expect(card.locator(".status")).to_have_text("Urgent")
    expect(card).to_contain_text("Affects: Logistics Customer Portal")
    card.get_by_role("link", name=re.compile("^Fix now")).click()
    expect(page.locator("#mod-actions")).to_be_visible()
    open_module(page, "alerts")
    reports = page.locator("#owner-summary-card .report-card")
    expect(reports).to_have_count(3)
    expect(reports.locator("h3")).to_have_text(["Owner summary", "IT detail report", "For insurer / bank"])
    expect(page.locator("#it-report-link")).to_have_attribute("href", "/report")
    expect(page.locator("#compliance-card")).to_contain_text("Readiness only, not a certificate")
    expect(page.locator("#compliance-list .bar")).to_have_count(3)
    expect(page.locator("#progress-chart")).to_be_hidden()   # no saved check yet
    page.locator("#progress-save").click()
    expect(page.locator("#progress-chart .column")).to_have_count(1)
    page.locator("#progress-save").click()
    expect(page.locator("#progress-chart .column")).to_have_count(2)
    expect(page.locator("#progress-chart .column-value").first).to_contain_text("₹")
    shot(page, "alerts-reports")


def test_ui_w2_settings(server, page):
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    open_module(page, "settings")
    titles = page.locator("#mod-settings .settings-grid > .card h2")
    expect(titles).to_have_text(["Business profile", "My account", "Your team",
                                 "Alerts on your phone", "Your data", "Expert view"])
    form = page.locator("#profile-form")
    expect(form.get_by_label("Business name")).to_have_value("Evergreen Infotech Solutions")
    form.get_by_label("Business name").fill("Evergreen Infotech")
    form.get_by_label("Yearly turnover in ₹").fill("8,00,00,000")   # R1-B: the exact figure
    form.get_by_label("Kind of business").select_option("clinic")
    form.get_by_label("Number of people").fill("25")
    form.get_by_role("button", name="Save").click()
    expect(page.locator("#profile-message")).to_contain_text("Saved")
    expect(page.locator("#company")).to_have_text("Evergreen Infotech")
    open_module(page, "home")
    expect(page.locator("#dash-share")).to_contain_text("% of your yearly turnover")   # the band is used at once
    expect(page.locator("#dash-greeting")).to_contain_text("Evergreen Infotech")
    open_module(page, "settings")
    expect(page.locator("#twofa-status")).to_contain_text("off")
    page.locator("#password-open").click()
    expect(page.locator("#password-dialog")).to_be_visible()
    expect(page.locator("#password-dialog [name=current]")).to_be_visible()
    shot(page, "settings-password-dialog", full=False)
    page.keyboard.press("Escape")
    expect(page.locator("#password-dialog")).to_be_hidden()
    page.locator("#delete-account").click()
    expect(page.locator("#delete-dialog")).to_contain_text("Type your business name")   # FIX-M3: real deletion
    page.locator("#delete-close").click()
    expect(page.locator("#delete-dialog")).to_be_hidden()
    expect(page.locator("#download-all")).to_have_attribute("href", "/api/export/all.json")
    page.locator("#advanced-toggle").check()   # Expert view reveals the old advanced modules
    expect(page.locator("#modules-nav a[data-module-link=money]")).to_be_visible()
    page.locator("#advanced-toggle").uncheck()
    shot(page, "settings")


def test_ui_w2_phone_width(server, page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(server)
    for module in ("actions", "habits", "alerts", "settings"):
        open_module(page, module)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390, module
        shot(page, f"phone-{module}", full=False)
