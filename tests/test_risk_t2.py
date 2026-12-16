"""RISK-T2: realistic ₹ figures (docs/evidence/RISK/RISK-T2-realistic-figures.md).

1. λ rule v2: each product counted once, and at most one successful break-in per asset per year
   (chance 1 - e^-λ, never above 1), instead of a Poisson count of full losses.
2. Turnover: loss sizes follow the band; any one incident is capped at 50% of turnover while calculating
   (stored amounts never change), with a plain note; without a band, a high loss above ₹10 crore is flagged.
"""
import json
import math
from types import SimpleNamespace

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.api.customer as customer_api
import app.api.inventory as inventory_api
from app.customer import business, profile
from app.db.models import Asset
from app.risk import planner, snapshot
from app.risk.engine import quantify_risk, simulate_annual_losses
from app.risk.lambda_rule import RULE_VERSION, annual_probability, asset_lambda
from tests.fake_request import ANALYST, VIEWER, as_user


def body(response):
    return response if isinstance(response, dict) else json.loads(response.body)


def intel_of(cves):
    return {cve: SimpleNamespace(epss=e, kev=k, cvss=c) for cve, (e, k, c) in cves.items()}


def asset(cves, loss=(1e5, 5e5, 1.5e6), tier="critical", internet=True, override=None):
    findings = [SimpleNamespace(software_id=1, cve_id=cve, label="affected") for cve in cves]
    return SimpleNamespace(id="A-1", criticality_tier=tier, internet_facing=internet, lambda_override=override,
                           lambda_override_reason=None, loss_low_inr=loss[0], loss_likely_inr=loss[1],
                           loss_high_inr=loss[2], software=[], findings=findings)


cve_value = st.tuples(st.floats(0, 1), st.booleans(), st.floats(0, 10))
cve_sets = st.dictionaries(st.from_regex(r"CVE-20\d\d-\d{4,5}", fullmatch=True), cve_value, max_size=40)
amounts = st.floats(0, 1e10)


# ---------- 1. λ rule v2 ----------
def test_rule_version_is_v2_and_the_chance_is_one_minus_e_to_minus_lambda():
    assert RULE_VERSION == "lambda-v3"
    assert annual_probability(0) == 0 and math.isclose(annual_probability(1.425), 0.7594915, rel_tol=1e-6)
    assert math.isclose(annual_probability(4.275), 1 - math.exp(-4.275)) and annual_probability(-1) == 0


@settings(max_examples=80, deadline=None)
@given(cves=cve_sets, tier=st.sampled_from(["critical", "high", "medium"]), internet=st.booleans())
def test_yearly_breach_chance_is_a_probability(cves, tier, internet):
    result = asset_lambda(asset(cves, tier=tier, internet=internet), {c: "affected" for c in cves}, intel_of(cves))
    assert 0 <= result["probability"] < 1 and math.isclose(result["probability"], annual_probability(result["lef"]))


@settings(max_examples=80, deadline=None)
@given(cves=cve_sets, extra=cve_value)
def test_one_more_cve_never_lowers_the_chance(cves, extra):
    """Monotonic in the number of CVEs: adding a weakness can only keep or raise the yearly chance."""
    labels = {c: "affected" for c in cves}
    before = asset_lambda(asset(cves), labels, intel_of(cves))["probability"]
    more = {**cves, "CVE-1999-0001": extra}
    after = asset_lambda(asset(more), {**labels, "CVE-1999-0001": "affected"}, intel_of(more))["probability"]
    assert after >= before - 1e-12


@settings(max_examples=40, deadline=None)
@given(cves=cve_sets, factor=st.floats(0, 1))
def test_controls_still_reduce_the_chance(cves, factor):
    labels = {c: "affected" for c in cves}
    plain = asset_lambda(asset(cves), labels, intel_of(cves))
    reduced = asset_lambda(asset(cves), labels, intel_of(cves), controls={"lambda": factor, "applied": []})
    assert reduced["probability"] <= plain["probability"] + 1e-12


def test_one_product_with_many_cves_is_combined_once_not_summed():
    """Three Confluence CVEs with EPSS ≈ 1 are one product: the success chance stays below the 95% ceiling,
    and the yearly chance of a break-in is below 1 (v1 expected 1.4 full losses a year of this asset)."""
    cves = {"CVE-2023-22515": (0.99995, True, 9.8), "CVE-2023-22518": (0.99999, True, 9.8), "CVE-2023-22527": (0.99999, True, 9.8)}
    result = asset_lambda(asset(cves, tier="high", internet=False), {c: "affected" for c in cves}, intel_of(cves))
    assert math.isclose(result["lef"], 0.02 * 1.425) and math.isclose(result["probability"], 1 - math.exp(-0.0285), rel_tol=1e-6)
    assert "at most once a year" in result["text"]


def test_a_simulated_year_has_at_most_one_incident():
    cves = {"CVE-2021-44228": (0.97, True, 10.0)}
    factors, years = simulate_annual_losses(asset(cves, loss=(5e5, 5e5, 5e5)), intel_of(cves))
    one_incident_at_most = 5e5 * 1.25 * (1 + 1.2)   # flat range × severity 1.25, plus the highest follow-on share (120%)
    assert years.max() <= one_incident_at_most + 1e-6 and years.min() == 0   # v1 could lose this 2-4 times in one year
    assert math.isclose(np.mean(years > 0), factors["probability"], abs_tol=0.01)


def test_override_is_turned_into_a_yearly_chance_too():
    result = quantify_risk(asset({}, override=2.0), {})
    assert math.isclose(result["lef"], 2.0)
    assert result["lambda"]["probability"] == pytest.approx(1 - math.exp(-2))


# ---------- 2. turnover cap ----------
def test_cap_and_note_values():
    assert profile.LOSS_CAP_SHARE == 0.5 and profile.SANITY_HIGH_INR == 10_00_00_000
    # deep test: no turnover → the typical small business (₹3 crore) is used, never "no cap"
    assert profile.loss_cap(None) == profile.loss_cap("nonsense") == 1_50_00_000
    assert profile.loss_cap("5cr_50cr") == 10_00_00_000 and profile.loss_cap("under_40l") == 12_50_000
    note = profile.loss_note(21_00_00_000, "5cr_50cr")
    assert note.startswith("Capped at ₹10 crore based on your turnover") and "₹21 crore" in note
    assert profile.loss_note(9_00_00_000, "5cr_50cr") is None
    assert profile.loss_note(10_00_00_001, None).startswith("This looks very large — please check")
    assert profile.loss_note(10_00_00_000, None) is None and profile.loss_note(None, None) is None


@settings(max_examples=60, deadline=None)
@given(values=st.lists(amounts, min_size=3, max_size=3), cap=amounts, epss=st.floats(0, 1), kev=st.booleans())
def test_no_simulated_year_ever_passes_the_cap(values, cap, epss, kev):
    low, likely, high = sorted(values)
    cves = {"CVE-2024-0001": (epss, kev, 9.8)}
    _, years = simulate_annual_losses(asset(cves, loss=(low, likely, high)), intel_of(cves), iterations=10_000, loss_cap=cap)
    assert years.max() <= cap + 1e-6 and years.min() >= 0


@settings(max_examples=25, deadline=None)
@given(cap=st.floats(1e4, 1e9))
def test_the_cap_never_raises_the_expected_loss(cap):
    cves = {"CVE-2024-0001": (0.9, True, 9.8)}
    big = asset(cves, loss=(1e7, 5e7, 2e8))
    _, plain = simulate_annual_losses(big, intel_of(cves))
    _, capped = simulate_annual_losses(big, intel_of(cves), loss_cap=cap)
    assert (capped <= plain + 1e-6).all() and (capped <= cap + 1e-6).all()   # same random years, each one cut
    assert quantify_risk(big, intel_of(cves), loss_cap=cap)["ale"] <= quantify_risk(big, intel_of(cves))["ale"] + 1e-6


def test_bad_caps_are_refused():
    for bad in (-1, float("nan"), float("inf"), True, "10"):
        with pytest.raises(ValueError):
            simulate_annual_losses(asset({}), {}, loss_cap=bad)


def test_snapshot_and_planner_use_the_same_cap():
    inputs = {"assets": [{"id": "A", "name": "A", "criticality_tier": "critical", "internet_facing": True,
                          "loss_low_inr": 1e8, "loss_likely_inr": 4e8, "loss_high_inr": 9e8,
                          "lambda_override": None, "lambda_override_reason": None, "cves": {"CVE-1": "affected"}}],
              "intel": {"CVE-1": {"epss": 0.9, "cvss": 9.8, "kev": True}},
              "scenarios": {key: {"lambda": 0.0} for key in ("phishing", "ransomware", "stolen_credentials", "misconfiguration", "supplier_breach")},
              "controls": {}, "profile": {"turnover_band": "1_5cr_5cr"}}
    capped = snapshot.run(inputs)["assets"][0]["ale"]
    assert capped <= profile.loss_cap("1_5cr_5cr")
    bigger = {**inputs, "profile": {"turnover_band": "over_50cr"}}
    assert snapshot.run(bigger)["assets"][0]["ale"] > capped
    old_style = {k: v for k, v in inputs.items() if k != "profile"}   # deep test: no turnover → typical ₹3 crore business
    assert snapshot.run(old_style)["assets"][0]["ale"] == capped
    planned = planner.simulate(inputs, planner.Draws(iterations=10_000))["assets"]["A"]
    assert planned <= profile.loss_cap("1_5cr_5cr")


# ---------- 2a. sizes follow the turnover ----------
def test_sizes_follow_the_turnover_band():
    assert business.presets() == business.PRESETS == {"small": 1_50_000, "medium": 6_00_000, "large": 15_00_000}   # RISK-T5
    assert business.presets("5cr_50cr") == {"small": 10_00_000, "medium": 40_00_000, "large": 1_00_00_000}
    assert business.presets("1_5cr_5cr")["large"] == 15_00_000
    errors = []
    assert business.check_loss("large", errors, "5cr_50cr") == {"loss_low_inr": 25_00_000, "loss_likely_inr": 1_00_00_000,
                                                                 "loss_high_inr": 3_00_00_000}
    assert business.size_of({"loss_likely_inr": 1_00_00_000, "loss_low_inr": 25_00_000}, "5cr_50cr") == "large"
    assert business.size_of({"loss_likely_inr": 25_00_000, "loss_low_inr": 6_25_000}, "5cr_50cr") == "large"   # older fixed size
    questions = business.public_questions("5cr_50cr")
    assert questions["sizes"][2]["words"].startswith("about ₹1 crore") and "turnover" in questions["sizes_rule"]
    assert set(questions["sizes_by_band"]) == {"", *profile.TURNOVER_BANDS}
    for band in profile.TURNOVER_BANDS:   # the biggest preset (Large × 3) stays below the 50% cap
        assert max(r["likely_inr"] for r in questions["sizes_by_band"][band]) * business.HIGH_MULTIPLE < profile.loss_cap(band)


# ---------- 2b/3. on a seeded database: cap at calculation time, data never rewritten ----------
def stored_losses(engine):
    with Session(engine) as db:
        return {a.id: (a.loss_low_inr, a.loss_likely_inr, a.loss_high_inr) for a in db.scalars(select(Asset).where(Asset.org_id == 1))}


def test_turnover_band_caps_at_calculation_time_and_keeps_the_typed_amounts(stored_db):
    before = stored_losses(stored_db)
    body(customer_api.set_profile(ANALYST, {"turnover_band": "under_40l"}))   # cap ₹12.5 lakh
    assert stored_losses(stored_db) == before   # never rewritten
    cap = profile.loss_cap("under_40l")
    inventory = inventory_api.inventory_list(VIEWER)["assets"]
    assert inventory
    for item in inventory:
        assert (item["loss_note"] is not None) == ((item["loss_high_inr"] or 0) > cap)
    with Session(stored_db) as db:
        for row in db.scalars(select(Asset).where(Asset.org_id == 1)):
            assert row.ale <= cap + 1e-6   # at most one incident a year, each at most the cap
    capped_total = body(customer_api.dashboard_summary(VIEWER))["parts"]["software_weaknesses"]
    body(customer_api.set_profile(ANALYST, {"turnover_band": None}))
    assert body(customer_api.dashboard_summary(VIEWER))["parts"]["software_weaknesses"] >= capped_total
    assert stored_losses(stored_db) == before


def test_wizard_sizes_use_the_band_when_known(stored_db):
    owner2 = as_user(org_id=2)
    body(customer_api.set_profile(owner2, {"turnover_band": "5cr_50cr"}))
    assert body(customer_api.business_questions(owner2))["sizes"][1]["likely_inr"] == 40_00_000
    assert body(customer_api.business_questions(VIEWER))["sizes"][1]["likely_inr"] == 6_00_000   # org 1: no band
    result = body(customer_api.business_wizard(owner2, {"answers": {"website": "wordpress"}, "losses": {"website": "medium"}}))
    assert result["ok"]
    saved = inventory_api.inventory_list(owner2)["assets"][0]
    assert (saved["loss_low_inr"], saved["loss_likely_inr"], saved["loss_high_inr"]) == (10_00_000, 40_00_000, 1_20_00_000)
    assert saved["loss_note"] is None
