"""S4-T1: the λ (yearly attack rate) rule v1 is written down, versioned, explained and overridable."""
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

import app.api.findings as findings_api
import app.api.risk as risk_api
import app.services.assessment as assessment
from app.db.models import Asset
from app.intel.ranges import load_nvd
from app.risk.engine import quantify_risk
from app.risk.lambda_rule import CALIBRATION, MAX_YEARLY_CHANCE, RULE_VERSION, asset_lambda, finding_lambda
from tests.fake_request import OWNER


def asset(tier="critical", internet=True, override=None):
    return SimpleNamespace(id="A", criticality_tier=tier, internet_facing=internet, lambda_override=override,
                           lambda_override_reason="from our incident log" if override is not None else None,
                           loss_low_inr=100_000, loss_likely_inr=400_000, loss_high_inr=1_000_000, software=[])


def intel(epss, kev=False):
    return SimpleNamespace(epss=epss, kev=kev, cvss=7.5)


def body(response):
    return response.status_code, json.loads(response.body)


def test_lambda_reference_case_by_hand():
    """v3: 0.02 (calibration) × critical (1.2) × internet (1.5) × KEV (2.5) × EPSS 0.8 = 0.072; yearly chance capped at 3%."""
    result = asset_lambda(asset(), {"CVE-1": "affected"}, {"CVE-1": intel(0.8, kev=True)})
    assert result["version"] == RULE_VERSION == "lambda-v3"
    assert math.isclose(result["tef"], CALIBRATION * 4.5) and math.isclose(result["vulnerability"], 0.8)
    assert result["text"].startswith("λ = 0.02 (calibration) × 1.2 (critical) × 1.5 (internet-facing) × 2.5 (KEV) × 0.80 "
                                     "(success chance, top 3 weaknesses, heuristic) = 0.072 per year (capped")
    assert math.isclose(result["probability"], MAX_YEARLY_CHANCE) and math.isclose(result["lef"], -math.log(1 - MAX_YEARLY_CHANCE))
    assert [step["value"] for step in result["steps"]] == [CALIBRATION, 1.2, 1.5, 2.5, 0.8]
    assert all(step["source"] for step in result["steps"])


def test_lambda_possibly_affected_counts_half():
    full = asset_lambda(asset("high", False), {"CVE-1": "affected"}, {"CVE-1": intel(0.4)})
    half = asset_lambda(asset("high", False), {"CVE-1": "possibly_affected"}, {"CVE-1": intel(0.4)})
    assert math.isclose(full["vulnerability"], 0.4) and math.isclose(half["vulnerability"], 0.2)
    assert math.isclose(half["lef"], CALIBRATION * 0.6 * 0.2)


def test_lambda_hand_typed_cves_still_count():
    result = asset_lambda(asset("medium", False), {"CVE-1": "hand-typed"}, {"CVE-1": intel(0.5)})
    assert math.isclose(result["lef"], CALIBRATION * 0.2 * 0.5) and result["cves"][0]["label"] == "hand-typed"


def test_lambda_epss_use_is_labelled_heuristic():
    result = asset_lambda(asset(), {"CVE-1": "affected"}, {"CVE-1": intel(0.1)})
    assert "30-day" in result["note"] and "heuristic" in result["note"].lower()
    assert "heuristic" in result["text"] and "heuristic" in risk_api.lambda_rule()["heuristic_note"].lower()


def test_lambda_success_chance_stays_between_1_and_95_percent():
    assert asset_lambda(asset(), {}, {})["vulnerability"] == 0.01
    many = {f"CVE-{i}": intel(0.9) for i in range(5)}
    assert asset_lambda(asset(), dict.fromkeys(many, "affected"), many)["vulnerability"] == 0.95


def test_lambda_override_replaces_the_rule_and_says_so():
    result = asset_lambda(asset(override=0.5), {"CVE-1": "affected"}, {"CVE-1": intel(0.8, kev=True)})
    assert result["lef"] == 0.5 and math.isclose(result["rule_lef"], -math.log(1 - MAX_YEARLY_CHANCE))
    assert "overridden by the user to 0.5 (from our incident log)" in result["text"]
    a = asset(override=0.0)
    a.software = [SimpleNamespace(cve_list=["CVE-1"])]
    assert quantify_risk(a, {"CVE-1": intel(0.8, kev=True)})["ale"] == 0


def test_lambda_per_finding_sentence():
    found = finding_lambda(asset(), "affected", intel(0.8, kev=True))
    assert found["lambda"] == 0.072
    assert found["text"] == ("λ = 0.072 because 0.02 (calibration) × 1.2 (critical) × 1.5 (internet-facing) × 2.5 (KEV) × "
                             "0.80 (EPSS 0.80, heuristic)")
    possibly = finding_lambda(asset(), "possibly_affected", intel(0.8))
    assert "× 0.5 (possibly affected)" in possibly["text"] and math.isclose(possibly["lambda"], CALIBRATION * 1.8 * 0.4)


def test_lambda_override_api(stored_db):
    before = risk_api.asset_lambda_api(OWNER, "EIS-WEB-01")
    assert before["override"] is None and before["version"] == "lambda-v3"
    result = risk_api.set_lambda_override(OWNER, "EIS-WEB-01", {"value": 0.25, "reason": "two incidents in 8 years"})
    assert result["ok"] and result["lef"] == 0.25 and "two incidents in 8 years" in result["text"]
    with Session(stored_db) as db:
        assert db.get(Asset, "EIS-WEB-01").lef == 0.25
    for bad in (-1, 1000, "lots", float("nan"), True):
        assert body(risk_api.set_lambda_override(OWNER, "EIS-WEB-01", {"value": bad}))[0] == 422
    assert body(risk_api.set_lambda_override(OWNER, "NOPE", {"value": 1}))[0] == 404
    assert body(risk_api.asset_lambda_api(OWNER, "NOPE"))[0] == 404
    cleared = risk_api.set_lambda_override(OWNER, "EIS-WEB-01", {"value": None})
    assert cleared["override"] is None and math.isclose(cleared["lef"], before["lef"])


def test_lambda_shown_on_each_finding(stored_db):
    with Session(stored_db) as db:
        load_nvd(db, json.loads((Path(__file__).parent / "fixtures" / "feeds" / "nvd_log4shell.json").read_text()))
        db.commit()
        assessment.recalculate_risk(db)
    found = [f for f in findings_api.findings(OWNER)["findings"] if f["cve_id"] == "CVE-2021-44228"][0]
    assert found["evidence"]["lambda"]["text"].startswith("λ = ")
    assert "internet-facing" in found["evidence"]["lambda"]["text"] and found["evidence"]["lambda"]["version"] == "lambda-v3"
    assert findings_api.finding(OWNER, found["id"])["evidence"]["lambda"] == found["evidence"]["lambda"]


@pytest.mark.parametrize("tier", ["critical", "high", "medium"])
def test_lambda_is_never_negative_or_nan(tier):
    for epss in (0.0, 0.001, 0.5, 1.0):
        result = asset_lambda(asset(tier), {"CVE-1": "possibly_affected"}, {"CVE-1": intel(epss, kev=True)})
        assert math.isfinite(result["lef"]) and result["lef"] >= 0
