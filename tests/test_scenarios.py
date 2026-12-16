"""S4-T2: non-CVE scenarios with labelled defaults, shown apart from CVE risk, overridable."""
import pytest
import json
import math

from hypothesis import given
from hypothesis import strategies as st

import app.api.risk as risk_api
import app.services.assessment as assessment
from app.risk.scenarios import DEFAULT_SOURCE, SCENARIOS, scenario_inputs, scenario_results, simulate_scenario
from tests.fake_request import OWNER


pytestmark = pytest.mark.usefixtures("scenarios_counted")   # real data only: these test the scenarios


def body(response):
    return response.status_code, json.loads(response.body)


def test_scenarios_five_with_labelled_defaults():
    result = scenario_results()
    assert [item["key"] for item in result["items"]] == ["phishing", "ransomware", "stolen_credentials", "misconfiguration", "supplier_breach",
                                                         "payment_fraud"]   # R1-B
    for item in result["items"]:
        assert item["uses_defaults"]
        for field in item["inputs"].values():
            assert field["is_default"] and field["source"] == DEFAULT_SOURCE
    assert "not figures quoted directly" in DEFAULT_SOURCE and "Change it" in DEFAULT_SOURCE


def test_scenarios_match_a_hand_check():
    """Expected loss = (1 - e^-λ) × average incident cost (RISK-T3: at most once a year); PERT average = (low + 4 × likely + high) / 6."""
    for item in scenario_results(iterations=200_000)["items"]:   # many years: little random wobble
        low, likely, high = SCENARIOS[item["key"]]["loss"]
        by_hand = -math.expm1(-SCENARIOS[item["key"]]["lambda"]) * (low + 4 * likely + high) / 6
        assert math.isclose(item["ale"], by_hand, rel_tol=0.03), (item["key"], item["ale"], by_hand)
    phishing = scenario_results()["items"][0]
    assert math.isclose(-math.expm1(-0.5) * (50_000 + 4 * 2_00_000 + 10_00_000) / 6, 121_320, abs_tol=1)   # R1-B: λ 0.6 → 0.5
    assert 111_000 < phishing["ale"] < 132_000


def test_scenarios_are_reproducible():
    assert scenario_results() == scenario_results()
    assert scenario_results(seed=1) != scenario_results(seed=2)


def test_scenarios_appear_separately_from_cve_risk(stored_db):
    data = assessment.dashboard_payload(1)
    assert data["aggregate_ale"] == round(sum(asset["ale"] for asset in data["assets"]), 2)   # CVE risk unchanged
    assert data["scenarios"]["total"]["ale"] > 0 and len(data["scenarios"]["items"]) == len(SCENARIOS) == 6


def test_scenarios_override_api(stored_db):
    status, result = body(risk_api.set_scenario(OWNER, "nope", {"lambda": 1}))
    assert status == 404
    for bad in ({"lambda": -1}, {"lambda": "x"}, {"loss_low": float("inf")}, {}, {"lambda": 400}, {"loss_low": 50_00_000}):
        assert body(risk_api.set_scenario(OWNER, "phishing", bad))[0] == 422, bad
    result = risk_api.set_scenario(OWNER, "phishing", {"lambda": 2.0})
    phishing = result["items"][0]
    assert phishing["lambda"] == 2.0 and phishing["inputs"]["lambda"]["source"] == "your value"
    assert phishing["inputs"]["loss_likely"]["is_default"] and not phishing["uses_defaults"]
    result = risk_api.set_scenario(OWNER, "phishing", {"loss_likely": 3_00_000})   # adds to the earlier change
    assert result["items"][0]["lambda"] == 2.0 and result["items"][0]["inputs"]["loss_likely"]["value"] == 3_00_000
    assert assessment.dashboard_payload(1)["scenarios"]["items"][0]["lambda"] == 2.0
    assert risk_api.reset_scenario(OWNER, "phishing")["items"][0]["uses_defaults"]
    assert risk_api.scenarios(OWNER)["items"][0]["lambda"] == 0.5   # R1-B: the demo org has no profile, so not scaled


@given(st.floats(0, 50), st.floats(0, 1e7), st.floats(0, 1e7), st.floats(0, 1e7))
def test_scenarios_never_negative_or_nan(lam, a, b, c):
    low, likely, high = sorted((a, b, c))
    inputs = scenario_inputs("phishing", {"lambda": lam, "loss_low": low, "loss_likely": likely, "loss_high": high})
    _, _, losses = simulate_scenario("phishing", inputs, iterations=500)
    assert (losses >= 0).all() and all(math.isfinite(v) for v in losses)
