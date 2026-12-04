"""S4-T6: sensitivity analysis (tornado chart) — which input moves the total expected loss most."""
import copy
import json
import math

import app.api.assessments as assessments_api
import app.api.risk as risk_api
from app.risk.convergence import REFERENCE_CASES
from app.risk.sensitivity import tornado
from tests.fake_request import OWNER


def test_sensitivity_bars_are_sorted_biggest_first_and_bracket_the_base():
    result = tornado(REFERENCE_CASES["small_company"]["inputs"])
    swings = [bar["swing"] for bar in result["bars"]]
    assert swings == sorted(swings, reverse=True) and len(swings) == 15   # R1-B: + payment fraud (2 bars)
    for bar in result["bars"]:
        assert bar["low"] <= result["base"] + result["base_error"] * 2 and bar["high"] >= result["base"] - result["base_error"] * 2
        assert math.isfinite(bar["low"]) and bar["low"] >= 0


def test_sensitivity_linear_inputs_move_the_total_by_the_expected_amount():
    """Phishing only: halving or raising the loss by half moves the ALE by exactly ∓ half of it (same random years)."""
    result = tornado(REFERENCE_CASES["phishing_only"]["inputs"])
    loss = next(bar for bar in result["bars"] if bar["name"] == "Phishing: loss per incident")
    assert math.isclose(loss["low"], result["base"] * 0.5, rel_tol=1e-6)
    assert math.isclose(loss["high"], result["base"] * 1.5, rel_tol=1e-6)
    assert result["bars"][0]["name"].startswith("Phishing")   # the only risk in this case is on top


def test_sensitivity_big_loss_guess_comes_out_on_top():
    inputs = copy.deepcopy(REFERENCE_CASES["log4shell_portal"]["inputs"])
    top = tornado(inputs)["bars"][0]["name"]
    assert top in ("Loss estimates of your assets (₹ if hit)", "How often your assets are hit (λ, all assets)",
                   "EPSS of your CVEs (chance of exploitation)")


def test_sensitivity_control_in_place_gets_an_if_missing_bar():
    inputs = copy.deepcopy(REFERENCE_CASES["phishing_only"]["inputs"])
    inputs["controls"] = {"answers": {"training": True}}
    bar = next(bar for bar in tornado(inputs)["bars"] if bar["name"] == "Control in place: training")
    assert bar["high_label"] == "if missing" and math.isclose(bar["high"], bar["low"] * math.expm1(-0.6) / math.expm1(-0.6 * 0.7), rel_tol=0.05)   # RISK-T3: (1-e^-λ)


def test_sensitivity_is_reproducible():
    inputs = REFERENCE_CASES["small_company"]["inputs"]
    assert tornado(inputs) == tornado(inputs)
    assert json.dumps(tornado(inputs)) == json.dumps(tornado(json.loads(json.dumps(inputs))))


def test_sensitivity_tornado_is_part_of_every_snapshot(stored_db):
    risk_api.set_controls(OWNER, {"answers": {"mfa": True}})
    saved = json.loads(assessments_api.create_assessment(OWNER, {}).body)
    analysis = saved["results"]["sensitivity"]
    assert analysis["bars"] and analysis["years"] == 10_000 and analysis["base"] == saved["results"]["total"]["ale"]
    assert any(bar["name"] == "Control in place: mfa" for bar in analysis["bars"])
    assert assessments_api.assessments(OWNER)["assessments"][0]["sensitivity"] == analysis
    assert assessments_api.verify(OWNER, saved["id"])["reproducible"]
    big = json.loads(assessments_api.create_assessment(OWNER, {"iterations": 100_000}).body)
    assert big["results"]["sensitivity"]["years"] == 10_000   # capped, so a big run stays quick
