"""UI-W2: the approved wireframe, part 2: Action Plan, habit answers (Yes / No / Not sure; Action Plan tasks since merge-habits), Alerts & Reports and
Settings (profile, password dialog, 2-step status, honest delete dialog, all my data). API checks first, then the
browser. The browser fixtures (server, page) come from tests/test_browser.py."""
# ruff: noqa: F811
import json
import os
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








def test_ui_w2_phone_width(server, page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(server)
    for module in ("actions", "alerts", "settings"):
        open_module(page, module)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390, module
        shot(page, f"phone-{module}", full=False)
