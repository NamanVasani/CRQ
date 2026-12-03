"""S4-T3: the controls questionnaire; each "yes" applies a documented, visible, changeable factor."""
import json
import math

from sqlalchemy.orm import Session

import app.api.risk as risk_api
import app.services.assessment as assessment
from app.db.models import Asset
from app.risk.controls import CONTROLS, DEFAULT_SOURCE, control_factors, controls_view
from app.risk.scenarios import scenario_results
from tests.fake_request import OWNER


def body(response):
    return response.status_code, json.loads(response.body)


def item(result, key):
    return next(i for i in result["items"] if i["key"] == key)


def test_controls_every_factor_is_documented():
    view = controls_view({})
    assert [c["key"] for c in view["controls"]] == ["mfa", "offline_backups", "edr", "patching", "training"]
    for control in view["controls"]:
        assert control["question"].endswith("?") and control["answer"] is False
        for effect in control["effects"]:
            assert 0 < effect["factor"] < 1 and effect["why"] and effect["source"] == DEFAULT_SOURCE
    assert control_factors({}) == {}   # every answer "no": nothing lowered


def test_controls_mfa_lowers_stolen_password_risk_and_shows_the_factor():
    before = scenario_results()
    factors = control_factors({"answers": {"mfa": True}})
    after = scenario_results(factors=factors)
    stolen_before, stolen_after = item(before, "stolen_credentials"), item(after, "stolen_credentials")
    assert math.isclose(stolen_after["lambda"], 0.3 * 0.3)
    assert stolen_after["ale"] < stolen_before["ale"] * 0.5
    assert stolen_after["controls"][0]["factor"] == 0.3
    assert "mfa: how often × 0.3" in stolen_after["controls"][0]["text"]
    assert item(after, "ransomware")["ale"] == item(before, "ransomware")["ale"]   # MFA doesn't touch ransomware


def test_controls_backups_lower_ransomware_cost_not_frequency():
    after = item(scenario_results(factors=control_factors({"answers": {"offline_backups": True}})), "ransomware")
    assert after["lambda"] == 0.06 and after["loss_used"] == [1_00_000, 5_00_000, 50_00_000]   # RISK-T5 defaults × 0.5


def test_controls_factors_multiply_when_two_controls_hit_the_same_risk():
    factors = control_factors({"answers": {"edr": True, "patching": True}})
    assert math.isclose(factors["cve"]["lambda"], 0.8 * 0.5) and len(factors["cve"]["applied"]) == 2


def test_controls_api_lowers_cve_risk_and_explains_it(stored_db):
    total_before = assessment.dashboard_payload(1)["aggregate_ale"]
    with Session(stored_db) as db:
        before = db.get(Asset, "EIS-WEB-01").lef
    result = risk_api.set_controls(OWNER, {"answers": {"patching": True}})
    assert result["ok"] and result["applied"]["cve"]["lambda"] == 0.5
    with Session(stored_db) as db:
        assert math.isclose(db.get(Asset, "EIS-WEB-01").lef, before * 0.5, rel_tol=1e-3)
    explained = risk_api.asset_lambda_api(OWNER, "EIS-WEB-01")
    assert "0.5 (patching control)" in explained["text"]
    assert any(step["name"].startswith("control: patching") for step in explained["steps"])
    assert assessment.dashboard_payload(1)["aggregate_ale"] < total_before * 0.6   # company CVE risk goes down too


def test_controls_user_can_change_a_factor_and_go_back(stored_db):
    risk_api.set_controls(OWNER, {"answers": {"mfa": True}, "factors": {"mfa.stolen_credentials": 0.1}})
    stolen = item(risk_api.scenarios(OWNER), "stolen_credentials")
    assert math.isclose(stolen["lambda"], 0.03) and stolen["controls"][0]["source"] == "your value"
    view = risk_api.controls(OWNER)
    mfa = view["controls"][0]
    assert mfa["answer"] and mfa["effects"][0]["factor"] == 0.1 and not mfa["effects"][0]["is_default"]
    risk_api.set_controls(OWNER, {"factors": {"mfa.stolen_credentials": None}})
    assert risk_api.controls(OWNER)["controls"][0]["effects"][0]["factor"] == 0.3
    risk_api.set_controls(OWNER, {"answers": {"mfa": False}})
    assert item(risk_api.scenarios(OWNER), "stolen_credentials")["lambda"] == 0.3


def test_controls_api_refuses_bad_input(stored_db):
    for bad in ({"answers": {"firewall": True}}, {"answers": {"mfa": "yes"}}, {"factors": {"mfa.ransomware": 0.5}},
                {"factors": {"mfa.stolen_credentials": 1.5}}, {"factors": {"mfa.stolen_credentials": -0.1}},
                {"factors": {"mfa.stolen_credentials": float("nan")}}):
        assert body(risk_api.set_controls(OWNER, bad))[0] == 422, bad


def test_controls_cover_every_control_in_the_questionnaire():
    assert set(CONTROLS) == {"mfa", "offline_backups", "edr", "patching", "training"}
