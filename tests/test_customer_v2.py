"""Customer UI v2 (V2-P1 onwards): plain answers built on the existing engines, per organisation."""
import json
import time

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

import app.api.customer as customer_api
from app.customer import actions, business, profile
from tests.fake_request import ANALYST, OWNER, VIEWER, as_user


pytestmark = pytest.mark.usefixtures("scenarios_counted")   # real data only: these test the scenarios


def body(response):
    return response if isinstance(response, dict) else json.loads(response.body)


# ---------- V2-P1: risk level ----------
@pytest.mark.parametrize("loss, level", [(0, "Low"), (2_99_999, "Low"), (3_00_000, "Medium"), (9_99_999, "Medium"),
                                         (10_00_000, "High"), (9e9, "High")])   # RISK-T5: ₹3 lakh / ₹10 lakh
def test_risk_level_without_turnover_uses_rupee_bands(loss, level):
    result = profile.risk_level(loss)
    assert result["level"] == level and "turnover" in result["rule"]


@pytest.mark.parametrize("loss, level", [(2_99_999, "Low"), (3_00_000, "Medium"), (8_99_999, "Medium"), (9_00_000, "High")])
def test_risk_level_with_turnover_uses_share_of_turnover(loss, level):
    result = profile.risk_level(loss, "1_5cr_5cr")   # counted as ₹3 crore: 1% = ₹3 lakh, 3% = ₹9 lakh
    assert result["level"] == level and result["turnover_band"] == "1_5cr_5cr"


def test_short_rupees_reads_like_an_owner_would_say_it():
    assert profile.rupees(75_000) == "₹75,000"
    assert profile.rupees(4_20_000) == "₹4.2 lakh"
    assert profile.rupees(5_00_000) == "₹5 lakh"
    assert profile.rupees(1_30_00_000) == "₹1.3 crore"


# ---------- V2-P1: dashboard summary ----------
def test_summary_has_level_one_rupee_line_and_three_cards(checked_db):
    data = body(customer_api.dashboard_summary(VIEWER))
    assert data["level"] in ("Low", "Medium", "High") and data["rule"]
    assert data["expected_loss_words"].startswith("Expected loss this year ≈ ₹")
    assert data["expected_loss"] == pytest.approx(data["parts"]["software_weaknesses"] + data["parts"]["other_risks"], abs=0.01)
    assert data["biggest_risk"]["text"] and data["quickest_fix"]["saved_inr"] > 0
    assert data["recent"] and all(item["text"] for item in data["recent"])
    for hidden in ("p50", "p95", "lambda", "aggregate_p95"):
        assert hidden not in json.dumps(data)   # the customer view hides the maths


def test_summary_level_follows_the_turnover_band(stored_db, checked_db):
    with pytest.raises(HTTPException):
        customer_api.set_profile(VIEWER, {"turnover_band": "5cr_50cr"})
    assert body(customer_api.set_profile(ANALYST, {"turnover_band": "nonsense"}))["ok"] is False
    saved = body(customer_api.set_profile(ANALYST, {"turnover_band": "over_50cr"}))
    assert saved["turnover_band"] == "over_50cr" and len(saved["bands"]) == 5
    data = body(customer_api.dashboard_summary(VIEWER))
    assert data["turnover_band"] == "over_50cr" and "turnover" in data["rule"]
    assert body(customer_api.get_profile(VIEWER))["turnover_band"] == "over_50cr"
    other = body(customer_api.get_profile(as_user(org_id=2)))
    assert other["turnover_band"] is None   # another organisation is not affected


def test_summary_of_an_empty_organisation_says_what_to_do(stored_db):
    data = body(customer_api.dashboard_summary(as_user(org_id=2)))
    assert data["has_assets"] is False and data["parts"]["software_weaknesses"] == 0   # other risks (phishing…) still count
    assert data["recent"][0]["kind"] == "none"


# ---------- V2-P1: My Business wizard ----------
def test_wizard_questions_have_pick_lists_and_loss_sizes():
    data = business.public_questions()
    ids = [q["id"] for q in data["questions"]]
    assert {"website", "accounting", "email"} <= set(ids)
    labels = " ".join(c["label"] for q in data["questions"] for c in q["choices"])
    for name in ("Tally", "WordPress", "Gmail", "Microsoft 365"):
        assert name in labels
    assert [s["key"] for s in data["sizes"]] == ["small", "medium", "large"]
    assert "what would it cost you" in data["loss_question"]


def test_wizard_creates_assets_with_software_and_loss(stored_db):
    owner2 = as_user(org_id=2)
    answers = {"website": "wordpress", "accounting": "tallyprime", "email": "m365", "remote": "no"}
    losses = {"website": "medium", "accounting": "large", "email": {"custom": "2,00,000"}}
    result = body(customer_api.business_wizard(owner2, {"answers": answers, "losses": losses}))
    assert result["ok"] and sorted(result["created"]) == ["Accounts computer", "Company email", "Company website"]
    from app.inventory.editing import list_inventory
    with Session(stored_db) as db:
        assets = {a["name"]: a for a in list_inventory(db, 2)}
    assert assets["Company website"]["source"] == "self-reported"
    assert assets["Company website"]["software"][0]["product"] == "WordPress"
    assert assets["Company website"]["software"][0]["version"] is None   # CRQ never guesses a version
    assert (assets["Company website"]["loss_low_inr"], assets["Company website"]["loss_likely_inr"],
            assets["Company website"]["loss_high_inr"]) == (150_000, 600_000, 1_800_000)   # RISK-T5 Medium = ₹6 lakh
    assert business.size_of(assets["Accounts computer"]) == "large"
    assert assets["Company email"]["loss_likely_inr"] == 200_000 and business.size_of(assets["Company email"]) == "custom"
    again = body(customer_api.business_wizard(owner2, {"answers": answers, "losses": losses}))
    assert again["ok"] and again["created"] == [] and len(again["skipped"]) == 3   # never duplicates


def test_wizard_refuses_bad_answers_and_saves_nothing(stored_db):
    owner2 = as_user(org_id=2)
    bad = body(customer_api.business_wizard(owner2, {"answers": {"website": "wordpress", "email": "carrier pigeon"},
                                                     "losses": {"website": {"custom": "lots"}}}))
    assert bad["ok"] is False and len(bad["errors"]) == 2
    with Session(stored_db) as db:
        from app.inventory.editing import list_inventory
        assert list_inventory(db, 2) == []
    with pytest.raises(HTTPException):
        customer_api.business_wizard(as_user(org_id=2, role="viewer"), {"answers": {"website": "wix"}})


def test_wizard_not_sure_leaves_the_loss_empty(stored_db):
    result = body(customer_api.business_wizard(as_user(org_id=2), {"answers": {"files": "gdrive"}, "losses": {"files": "unsure"}}))
    assert result["ok"]
    with Session(stored_db) as db:
        from app.inventory.editing import list_inventory
        asset = list_inventory(db, 2)[0]
    assert asset["loss_likely_inr"] is None and business.size_of(asset) is None


# ---------- V2-P1: actions behind "quickest fix" ----------
def split(tasks):
    """(rank groups of the real fixes, of the chores on systems, of the habits)."""
    chores = [t for t in tasks if actions.is_chore(t)]
    habits_ = [t for t in tasks if not t.get("asset_id")]
    return ([actions.rank(t)[0] for t in tasks if t not in chores and t not in habits_],
            [actions.rank(t)[0] for t in chores], [actions.rank(t)[0] for t in habits_])


def test_action_tasks_come_from_findings_and_protections(stored_db):
    with Session(stored_db) as db:
        plan = actions.action_plan(db, 1)
    kinds = {task["kind"] for task in plan["tasks"]}
    assert {"update", "habit"} <= kinds <= {"update", "habit", "system"}   # FIX-M2: also tasks about one system
    update = next(t for t in plan["tasks"] if t["key"].startswith("update:"))
    assert update["task"].startswith("Update ") and update["cves"] and update["time"]
    groups = [actions.rank(t)[0] for t in plan["tasks"]]   # deep test: KEV, out of support, EPSS ≥ 10%, the rest, chores
    fixes, chores, habits_ = split(plan["tasks"])   # chores ("find the version") come after the real fixes, habits last
    assert fixes == sorted(fixes) and chores == [4] * len(chores) and groups == fixes + chores + habits_
    start = time.perf_counter()
    with Session(stored_db) as db:
        assert actions.action_plan(db, 1) == plan   # same inputs, same answer (and cached)
    assert time.perf_counter() - start < 5


# ---------- V2-P2: Action Plan ----------
def test_action_plan_api_ranks_tasks_with_cost_time_and_saving(stored_db):
    data = body(customer_api.action_plan(VIEWER, ""))
    assert data["ok"] and data["budget"] is None and data["tasks"]
    for task in data["tasks"]:
        assert {"key", "task", "cost_inr", "time", "saved_inr", "cves", "why"} <= set(task)
    groups = [actions.rank(t)[0] for t in data["tasks"]]   # deep test: one priority order (actions.rank)
    fixes, chores, habits_ = split(data["tasks"])
    assert fixes == sorted(fixes) and groups == fixes + chores + habits_ and data["today"] == min(3, len(data["tasks"]))
    assert data["top"]["keys"] == [t["key"] for t in data["tasks"][:3]]
    assert body(customer_api.action_plan(VIEWER, "lots"))["ok"] is False


def test_action_plan_budget_picks_what_fits(stored_db):
    data = body(customer_api.action_plan(VIEWER, "20,000"))
    assert data["budget"] == 20_000 and data["spent_inr"] <= 20_000
    picked = [t for t in data["tasks"] if t["in_budget"]]
    assert len(picked) == data["within_budget"] and sum(t["cost_inr"] for t in picked) <= 20_000
    assert data["saved_inr"] > 0
    nothing = body(customer_api.action_plan(VIEWER, "0"))
    assert all(t["cost_inr"] == 0 for t in nothing["tasks"] if t["in_budget"])   # only the free tasks fit ₹0


def test_mark_done_ticks_off_and_a_protection_task_changes_the_risk(stored_db):
    before = body(customer_api.dashboard_summary(VIEWER))["expected_loss"]
    tasks = body(customer_api.action_plan(VIEWER, ""))["tasks"]
    needs = next(t for t in tasks if t.get("needs_version"))   # an update needs its new version (POST …/version)
    assert customer_api.action_done(ANALYST, {"key": needs["key"], "done": True}).status_code == 409
    update = next(t for t in tasks if t["asset_id"] and not t.get("needs_version"))
    assert body(customer_api.action_done(ANALYST, {"key": update["key"], "done": True}))["ok"]
    data = body(customer_api.action_plan(VIEWER, ""))
    assert update["key"] not in {t["key"] for t in data["tasks"]}
    assert data["done"][0]["key"] == update["key"] and data["done"][0]["done_on"]
    assert body(customer_api.action_done(ANALYST, {"key": "control:mfa", "done": True}))["ok"]
    habits_now = {q["key"]: q["answer"] for q in body(customer_api.habits_view(VIEWER))["questions"]}
    assert habits_now["mfa"] is True   # marking the MFA task done = answering "yes"
    assert body(customer_api.dashboard_summary(VIEWER))["expected_loss"] < before
    assert body(customer_api.action_done(ANALYST, {"key": update["key"], "done": False}))["ok"]   # undo
    assert update["key"] in {t["key"] for t in body(customer_api.action_plan(VIEWER, ""))["tasks"]}
    assert body(customer_api.action_done(ANALYST, {"key": "update:nope:1", "done": True}))["ok"] is False
    assert body(customer_api.action_done(ANALYST, {"key": "control:mfa", "done": "yes"}))["ok"] is False
    with pytest.raises(HTTPException):
        customer_api.action_done(VIEWER, {"key": "control:mfa", "done": True})
    other = body(customer_api.action_plan(as_user(org_id=2), ""))
    assert all(t["kind"] == "habit" for t in other["tasks"]) and other["done"] == []   # per organisation


def test_action_tasks_keep_their_cve_ids_for_details(stored_db):
    tasks = body(customer_api.action_plan(VIEWER, ""))["tasks"]
    log4j = next(t for t in tasks if "Log4j" in t["task"])
    assert log4j["cves"] == ["CVE-2021-44228"]


# ---------- V2-P2: habit answers (Action Plan habit tasks) ----------
def test_habits_has_10_to_15_plain_questions_score_and_rupees(stored_db):
    data = body(customer_api.habits_view(VIEWER))
    assert 10 <= data["total"] <= 16 and data["score"] == 0 and data["out_of"] == 100
    controls = [q for q in data["questions"] if q["kind"] == "control"]
    assert len(controls) == 5 and all(q["saved_inr"] > 0 for q in controls)   # each would save ₹
    assert all(q["saved_inr"] is None for q in data["questions"] if q["kind"] == "habit")   # honest: not in the ₹ model


def test_habits_save_changes_score_controls_and_risk(stored_db):
    before = body(customer_api.dashboard_summary(VIEWER))["expected_loss"]
    saved = body(customer_api.habits_save(ANALYST, {"answers": {"mfa": True, "own_accounts": True, "logs": True}}))
    assert saved["ok"] and saved["yes"] == 3 and saved["score"] == round(300 / 16)
    assert saved["saved_by_yes_inr"] > 0
    from app.api.risk import controls_view
    assert next(c for c in controls_view(1)["controls"] if c["key"] == "mfa")["answer"] is True   # same as the expert screen
    assert body(customer_api.dashboard_summary(VIEWER))["expected_loss"] < before
    again = body(customer_api.habits_save(ANALYST, {"answers": {"logs": False}}))
    assert again["yes"] == 2   # only what was sent changes
    assert body(customer_api.habits_save(ANALYST, {"answers": {"magic": True}}))["ok"] is False
    assert body(customer_api.habits_save(ANALYST, {"answers": {"mfa": "yes"}}))["ok"] is False
    with pytest.raises(HTTPException):
        customer_api.habits_save(VIEWER, {"answers": {"mfa": False}})
    assert body(customer_api.habits_view(as_user(org_id=2)))["yes"] == 0   # per organisation


# ---------- V2-P3: Alerts, Reports & Compliance ----------
LOG4SHELL = "CVE-2021-44228"


def test_alerts_in_plain_words_only_for_this_organisations_software(stored_db):
    from app.services import alerts
    alerts.run_kev_alerts({"CVE-2014-0160": "2022-05-04"})   # the first run is a baseline
    alerts.run_kev_alerts({"CVE-2014-0160": "2022-05-04", LOG4SHELL: "2026-11-29"})
    plain = body(customer_api.alerts_plain(VIEWER))["alerts"]
    assert len(plain) == 1
    alert = plain[0]
    assert "Apache Log4j 2.14.1" in alert["text"] and "Logistics Customer Portal" in alert["text"]
    assert alert["what_to_do"].startswith("Update Apache Log4j") and alert["cve_id"] == LOG4SHELL
    assert LOG4SHELL not in alert["text"] + alert["what_to_do"]   # the ID only in Details
    assert body(customer_api.alerts_plain(as_user(org_id=2)))["alerts"] == []   # not another org's software
    assert "Attackers have started using" in body(customer_api.dashboard_summary(VIEWER))["recent"][0]["text"]


def test_compliance_readiness_follows_the_habits_and_says_it_is_not_certification(stored_db):
    data = body(customer_api.reports(VIEWER))
    names = [f["name"] for f in data["compliance"]["frameworks"]]
    assert names == ["DPDP Act 2023 (personal data)", "CERT-In guidelines (cyber incidents)", "ISO 27001 basics"]
    assert all(f["percent"] == 0 and f["words"] == "Early stage" for f in data["compliance"]["frameworks"])
    assert "not a certification" in data["compliance"]["disclaimer"]
    customer_api.habits_save(ANALYST, {"answers": {"report_6h": True, "logs": True, "incident_plan": True, "patching": True,
                                                   "mfa": True}})
    certin = next(f for f in body(customer_api.reports(VIEWER))["compliance"]["frameworks"] if f["key"] == "certin")
    assert certin["percent"] == 83 and certin["words"] == "Mostly ready" and certin["missing"] == ["Protect every computer against malware"]


def test_compliance_every_item_is_a_real_habit_question():
    from app.customer import compliance, habits
    for framework in compliance.FRAMEWORKS:
        assert {key for key, _ in framework["items"]} <= set(habits.KINDS)
    full = compliance.readiness(dict.fromkeys(habits.KINDS, True))
    assert all(f["percent"] == 100 and f["missing"] == [] for f in full["frameworks"])


def test_progress_over_time_from_saved_checks(stored_db):
    assert body(customer_api.reports(VIEWER))["progress"] == []
    from app.risk.snapshot import save_snapshot
    with Session(stored_db) as db:
        save_snapshot(db, 1)
        db.commit()
    customer_api.habits_save(ANALYST, {"answers": {"mfa": True}})
    with Session(stored_db) as db:
        save_snapshot(db, 1)
        db.commit()
    points = body(customer_api.reports(VIEWER))["progress"]
    assert len(points) >= 2 and points[0]["change"] is None and points[-1]["change"] < 0   # MFA lowered the loss


def test_owner_summary_page_is_one_printable_page_in_plain_words(stored_db, checked_db):
    customer_api.habits_save(ANALYST, {"answers": {"mfa": True}})
    response = customer_api.owner_summary(OWNER)
    html = response.body.decode()
    assert response.status_code == 200 and "<script>" not in html and "style=" not in html
    for text in ("Cyber risk summary for the owner", "Expected loss this year ≈ ₹", "Largest ₹ share", "Do these first",
                 "Good habits in place:</strong> 1 of 16 (score 6 / 100", "Compliance readiness", "<meter",
                 "not a certification", "Save as PDF"):
        assert text in html, text
    for hidden in ("P95", "P50", "λ", LOG4SHELL):
        assert hidden not in html, hidden
    from app.customer import owner_report
    from app.risk.snapshot import save_snapshot
    assert "Progress over time" not in html   # one saved day is no progress yet: no empty heading
    with Session(stored_db) as db:
        data = owner_report.owner_data(db, 1)
        save_snapshot(db, 1)
        assert "Progress over time" in owner_report.render(owner_report.owner_data(db, 1))   # a saved day brings the section
    data["company"] = "<b>Evil & Co</b>"
    assert "&lt;b&gt;Evil &amp; Co&lt;/b&gt;" in owner_report.render(data)   # every value is escaped
