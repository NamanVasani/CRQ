"""S4-T7: every ₹ figure can be explained: inputs → formula → result, data dates and assumptions."""
import pytest
import json
import math

import app.api.assessments as assessments_api
import app.api.risk as risk_api
import app.services.assessment as assessment
from tests.fake_request import OWNER

pytestmark = pytest.mark.usefixtures("scenarios_counted")   # real data only: these test the scenarios


KEYS = ("title", "result", "result_text", "formula", "steps", "inputs", "data_dates", "assumptions")


def body(response):
    return response.status_code, json.loads(response.body)


def check(explained):
    assert set(KEYS) <= set(explained), explained
    assert explained["formula"] and explained["steps"] and explained["assumptions"]
    for item in explained["inputs"]:
        assert item["name"] and item["source"], item   # every input says where it comes from
    assert math.isfinite(explained["result"]) and explained["result"] >= 0
    return explained


def test_explain_company_figures_match_the_dashboard(stored_db):
    data = assessment.dashboard_payload(1)
    ale = check(risk_api.explain(OWNER, "company", "ale"))
    assert ale["result"] == data["aggregate_ale"] and "±" in ale["result_text"] and len(ale["inputs"]) == len(data["assets"])
    assert "threat data (last successful download)" in ale["data_dates"]
    for field in ("p50", "p95"):
        assert check(risk_api.explain(OWNER, "company", field))["result"] == data[f"aggregate_{field}"]


def test_explain_asset_shows_lambda_formula_and_a_hand_check(stored_db):
    data = assessment.dashboard_payload(1)
    asset = data["assets"][0]
    ale = check(risk_api.explain(OWNER, "asset", "ale", asset["id"]))
    assert ale["result"] == asset["ale"]
    assert any(step.startswith("λ = ") for step in ale["steps"])
    assert any("severity scale" in step for step in ale["steps"])
    hand = next(step for step in ale["steps"] if step.startswith("hand check"))
    by_hand = float(hand.rsplit("₹", 1)[1].split(" ")[0].replace(",", ""))
    assert abs(by_hand - asset["ale"]) <= 3 * asset["ale_error"] + 1   # the simulation agrees with the formula
    assert any("heuristic" in text.lower() for text in ale["assumptions"])
    assert check(risk_api.explain(OWNER, "asset", "p95", asset["id"]))["result"] == asset["p95"]
    loss = check(risk_api.explain(OWNER, "asset", "loss", asset["id"]))
    assert "your estimate" in loss["inputs"][0]["source"]


def test_explain_scenarios_show_defaults_controls_and_hand_check(stored_db):
    risk_api.set_controls(OWNER, {"answers": {"mfa": True}})
    stolen = check(risk_api.explain(OWNER, "scenario", "ale", "stolen_credentials"))
    assert any("Control: mfa" == item["name"] for item in stolen["inputs"])
    assert any("default" in item["source"].lower() for item in stolen["inputs"])
    assert any(step.startswith("hand check") for step in stolen["steps"])
    for field in ("p95", "loss"):
        check(risk_api.explain(OWNER, "scenario", field, "phishing"))
    total = check(risk_api.explain(OWNER, "scenarios", "ale", "total"))
    assert total["result"] == assessment.dashboard_payload(1)["scenarios"]["total"]["ale"]
    check(risk_api.explain(OWNER, "scenarios", "p95", "total"))


def test_explain_snapshot_figures(stored_db):
    saved = json.loads(assessments_api.create_assessment(OWNER, {}).body)
    total = check(risk_api.explain(OWNER, "snapshot", "total", str(saved["id"])))
    assert total["result"] == saved["results"]["total"]["ale"]
    assert any(item["value"] == saved["input_hash"] for item in total["inputs"])
    assert total["data_dates"] == saved["data_dates"]
    for field in ("cve", "other", "tornado"):
        check(risk_api.explain(OWNER, "snapshot", field, str(saved["id"])))


def test_explain_unknown_things_are_404(stored_db):
    for args in (("company", "nope"), ("asset", "ale", "NOPE"), ("scenario", "ale", "nope"), ("snapshot", "total", "999"),
                 ("snapshot", "total", "x"), ("planet", "ale")):
        assert body(risk_api.explain(OWNER, *args))[0] == 404, args
