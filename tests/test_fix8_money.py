"""fix-8 findings 2, 4, 5, 6: no fake ₹ savings, one answer on the Dashboard, honest range words, exact actions."""
import json

import pytest
from sqlalchemy.orm import Session

import app.api.customer as customer_api
from app.customer import actions
from app.main import app
from tests.asgi_client import Client
from tests.fake_request import ANALYST, VIEWER
from tests.test_fix_m2 import sign_up

pytestmark = pytest.mark.usefixtures("scenarios_counted")


def body(response):
    return response if isinstance(response, dict) else json.loads(response.body)


def expected_now():
    return body(customer_api.dashboard_summary(VIEWER))["expected_loss"]


def plan_now():
    return body(customer_api.action_plan(VIEWER))


def drop_if_done(tasks):
    """The Dashboard figure if these tasks were done. Updates now count only with a confirmed new version
    (tests/test_mark_done_version.py checks that real drop against real version ranges); here the same engine run
    with their weaknesses gone, which is exactly what a confirmed safe version does."""
    from app.services.assessment import expected_loss_with
    fixed, answers = {}, {}
    for task in tasks:
        for cve in task["cves"]:
            fixed.setdefault(task["asset_id"], set()).add(cve)
        if task["key"].startswith("control:"):
            answers[task["key"].split(":", 1)[1]] = True
    with Session(customer_api.engine) as db:
        return expected_loss_with(db, 1, answers, fixed)


def test_case4_every_rupee_line_is_the_real_dashboard_drop(stored_db):
    plan = plan_now()
    priced = [t for t in plan["tasks"] if t["saved_inr"] > 0]
    assert priced, "the stored test business has update tasks that lower its risk"
    for task in [t for t in priced if t["key"].startswith(("update:", "upgrade:"))][:3]:
        assert expected_now() - drop_if_done([task]) == pytest.approx(task["saved_inr"], abs=1.0), task["key"]
    for task in [t for t in priced if t["key"].startswith("control:")][:1]:
        before = expected_now()
        assert body(customer_api.action_done(ANALYST, {"key": task["key"], "done": True}))["ok"]
        assert before - expected_now() == pytest.approx(task["saved_inr"], abs=1.0), task["key"]
        assert body(customer_api.action_done(ANALYST, {"key": task["key"], "done": False}))["ok"]
        assert expected_now() == pytest.approx(before, abs=0.01)


def test_what_if_for_all_open_tasks_matches_marking_them_done(stored_db):
    plan = plan_now()
    picked = [t for t in plan["tasks"] if t["key"].startswith(("update:", "upgrade:"))][:4]
    result = actions.what_if(Session(stored_db), 1, [t["key"] for t in picked])
    assert result["after"] == pytest.approx(drop_if_done(picked), abs=1.0)


def test_today_total_is_the_real_drop(stored_db):
    summary = body(customer_api.dashboard_summary(VIEWER))
    picked = [t for t in plan_now()["tasks"] if t["key"] in {f["key"] for f in summary["top_fixes"]}
              and not t["key"].startswith("habit:")]
    assert drop_if_done(picked) == pytest.approx(summary["top_after"], abs=1.0)


@pytest.fixture
def client(empty_db):
    return Client(app)


@pytest.mark.parametrize("who", ["A", "B"])
def test_case4_chores_and_unpriced_tasks_show_no_rupees(client, who):
    sign_up(client, who)
    tasks = client.get("/api/v2/actions").json()["tasks"]
    for task in tasks:
        if task["key"].startswith(("version:", "vendor:")):
            assert task["saved_inr"] == 0 and task["saving_note"] == "Helps CRQ check this system properly."
        if task["saved_inr"] == 0:
            assert task["saving_note"]
    assert any(t["key"].startswith(("version:", "vendor:")) for t in tasks)


def test_case6_do_this_first_is_action_plan_one_and_the_top_system(stored_db):
    summary = body(customer_api.dashboard_summary(VIEWER))
    first = plan_now()["tasks"][0]
    assert summary["quickest_fix"]["key"] == first["key"]
    assert summary["top_fixes"][0]["key"] == first["key"]
    if first.get("asset_id"):
        assert summary["systems"][0]["id"] == first["asset_id"]
        assert summary["systems"][0]["main_fix"] == first["task"]
    assert summary["biggest_risk"]["text"].endswith("(its share of your expected loss).")


def test_finding6_update_tasks_name_the_safe_version(stored_db):
    plan = plan_now()
    for task in plan["tasks"]:
        if task.get("target_version"):
            assert task["task"].endswith(task["target_version"]), task["task"]


def test_case7_range_words_for_a_real_account(stored_db):
    summary = body(customer_api.dashboard_summary(VIEWER))
    rng = summary["likely_range"]
    assert 0 < rng["chance_any"] <= 1 and rng["loss_when_hit"] > 0
    assert rng["words"].endswith(f"≈ {customer_api.profile.rupees(summary['expected_loss'])} a year.")
    assert rng["words"].startswith(("In most years nothing happens", "Most years bring some loss", "Almost every year"))


def test_case7_empty_account_has_no_range_text(client):
    sign_up(client, "A", with_systems=False)   # empty account: no text, no error
    data = client.get("/api/v2/summary").json()
    assert data["likely_range"]["words"] == "" and data["expected_loss"] == 0


def test_owner_pdf_has_the_same_range_words(stored_db):
    from app.customer import owner_report
    with Session(stored_db) as db:
        data = owner_report.owner_data(db, 1)
    html = owner_report.render(data)
    from html import escape
    assert escape(data["summary"]["likely_range"]["words"]) in html and "Largest ₹ share" in html


def test_finding6_the_safe_version_is_in_the_task_and_the_dashboard(stored_db, monkeypatch):
    from app.customer import confirm
    monkeypatch.setattr(confirm, "safe_target", lambda *args, **kwargs: "2.17.1")
    actions._plans.clear()
    plan = plan_now()
    log4j = next(t for t in plan["tasks"] if t["key"] == "update:EIS-WEB-01:1")
    assert log4j["task"] == "Update Apache Log4j 2.14.1 on Logistics Customer Portal to 2.17.1 or newer"
    summary = body(customer_api.dashboard_summary(VIEWER))
    row = next(r for r in summary["systems"] if r["id"] == "EIS-WEB-01")
    first = next(t for t in plan["tasks"] if t.get("asset_id") == "EIS-WEB-01")
    assert row["main_fix"] == first["task"]
    actions._plans.clear()
