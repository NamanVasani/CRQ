"""S7-T3: the budget planner. Knapsack = brute force on small cases; fair "before vs after" with the
same random numbers; overlaps shown as assumptions; the API is per org and reproducible."""
import json
from itertools import combinations

import numpy as np
import pytest
from fastapi import HTTPException
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy.orm import Session

import app.api.planner as planner_api
from app.risk import planner
from app.risk.snapshot import collect_inputs
from tests.fake_request import OWNER, VIEWER

PATCH_WEB = {"name": "Patch Log4j on the portal", "cost_inr": "40,000", "fixes": [{"asset_id": "EIS-WEB-01", "cve_id": "CVE-2021-44228"}]}
PATCH_VPN = {"name": "Patch the VPN", "cost_inr": 60000, "fixes": [{"asset_id": "EIS-VPN-01", "cve_id": "CVE-2023-4966"}]}
PATCH_MFT = {"name": "Patch MOVEit", "cost_inr": 150000, "fixes": [{"asset_id": "EIS-MFT-01", "cve_id": "CVE-2023-34362"}]}
MFA = {"name": "MFA for everyone", "cost_inr": 25000, "controls": ["mfa"]}


def body(response):
    return response if isinstance(response, dict) else json.loads(response.body)


@pytest.fixture
def inputs(stored_db):
    with Session(stored_db) as db:
        return collect_inputs(db, 1)


items_strategy = st.lists(st.tuples(st.integers(0, 50), st.floats(-5, 100, allow_nan=False).map(lambda v: round(v, 2))),
                          min_size=0, max_size=8)


@given(items=items_strategy, budget=st.integers(0, 120))
def test_planner_knapsack_matches_brute_force(items, budget):
    chosen, cost, value = planner.knapsack(items, budget)
    _, best_cost, best_value = planner.brute_force(items, budget)
    assert value == pytest.approx(best_value) and cost <= budget
    assert cost == best_cost   # same saving, and never a dearer set for it
    assert cost == sum(items[i][0] for i in chosen) and value == pytest.approx(sum(items[i][1] for i in chosen))


def test_planner_knapsack_examples():
    assert planner.knapsack([(60, 10), (50, 9), (50, 9)], 100) == ([1, 2], 100, 18)   # two small beat one big
    assert planner.knapsack([(10, 5)], 9) == ([], 0, 0.0)                              # over budget
    assert planner.knapsack([(0, 3), (5, -1)], 0) == ([0], 0, 3)                        # free fix in; harmful one never


def test_planner_poisson_counts_follow_lambda_and_never_grow_when_lambda_drops():
    u = np.random.default_rng(1).random(200_000)
    for lam in (0.05, 0.6, 3.0):
        assert planner.poisson_counts(u, lam).mean() == pytest.approx(lam, rel=0.02)
    assert (planner.poisson_counts(u, 0.4) <= planner.poisson_counts(u, 0.9)).all()
    assert planner.poisson_counts(u, 0).sum() == 0


def test_planner_same_random_numbers_before_and_after(inputs):
    draws = planner.Draws()
    first, again = planner.simulate(inputs, draws), planner.simulate(inputs, planner.Draws())
    assert first == again   # reproducible
    options, _ = planner.check_options([PATCH_WEB], inputs)
    after = planner.simulate(planner.apply_options(inputs, options), draws)
    for asset_id, value in first["assets"].items():
        if asset_id == "EIS-WEB-01":
            assert after["assets"][asset_id] < value
        else:
            assert after["assets"][asset_id] == value   # untouched assets: exactly the same years
    assert after["scenarios"] == first["scenarios"]


def true_best(inputs, options, budget):
    """Brute force on the REAL objective: simulate every affordable set together."""
    draws = planner.Draws()
    base = planner.simulate(inputs, draws)["total"]
    best = (0.0, 0, ())
    for size in range(1, len(options) + 1):
        for chosen in combinations(range(len(options)), size):
            cost = sum(options[i]["cost_inr"] for i in chosen)
            if cost <= budget:
                saved = base - planner.simulate(planner.apply_options(inputs, [options[i] for i in chosen]), draws)["total"]
                if saved > best[0] + 1e-6 or (abs(saved - best[0]) <= 1e-6 and cost < best[1]):
                    best = (saved, cost, chosen)
    return best


@pytest.mark.parametrize("budget", [0, 50_000, 100_000, 160_000, 250_000])
def test_planner_matches_brute_force_on_real_simulations_when_options_dont_overlap(inputs, budget):
    options, errors = planner.check_options([PATCH_WEB, PATCH_VPN, PATCH_MFT], inputs)
    assert not errors
    result = planner.plan(inputs, options, budget)
    saved, cost, chosen = true_best(inputs, options, budget)
    assert [o["name"] for o in result["chosen"]] == [options[i]["name"] for i in chosen]
    assert result["reduction"] == pytest.approx(saved, abs=0.01) and result["spent_inr"] == cost
    assert result["reduction"] == pytest.approx(result["sum_of_separate_savings"], abs=0.05)   # no overlap: adds up


def test_planner_overlaps_are_shown_and_the_real_combined_saving_is_used(inputs):
    twin = {**PATCH_WEB, "name": "Replace the portal", "cost_inr": 90000}
    options, _ = planner.check_options([PATCH_WEB, twin, MFA, {**MFA, "name": "MFA again"}], inputs)
    result = planner.plan(inputs, options, 1_000_000)
    text = " ".join(result["assumptions"])
    assert "overlap: both fix CVE-2021-44228 on EIS-WEB-01" in text and "both add the mfa control" in text
    assert result["reduction"] < result["sum_of_separate_savings"]   # honest: not the plain sum
    assert result["before"]["ale"] - result["after"]["ale"] == pytest.approx(result["reduction"], abs=0.02)


def test_planner_every_rupee_is_explained(inputs):
    options, _ = planner.check_options([PATCH_WEB, PATCH_VPN, MFA], inputs)
    result = planner.plan(inputs, options, 100_000)
    changes = sum(a["change"] for a in result["per_asset"]) + sum(s["change"] for s in result["per_scenario"])
    assert -changes == pytest.approx(result["reduction"], abs=0.5)
    assert result["headline"].startswith(f"Spend ₹{planner.rupees(result['spent_inr'])[1:]} → reduce expected loss by ₹")
    for option in result["options"]:
        assert option["reduction_alone"] is not None and "payback_years" in option
    assert any("same random numbers" in a for a in result["assumptions"])
    assert any("0/1 knapsack" in a for a in result["assumptions"])


def test_planner_checks_the_options(inputs):
    _, errors = planner.check_options([{"name": "", "cost_inr": "-5"}, {"name": "X", "cost_inr": 1, "controls": ["magic"]},
                                       {"name": "Y", "cost_inr": 1, "fixes": [{"asset_id": "EIS-DB-01", "cve_id": "CVE-2021-44228"}]},
                                       {"name": "Z", "cost_inr": 1}], inputs)
    assert any("name must be" in e for e in errors) and any("must be 0 or more" in e for e in errors)
    assert any("unknown control: magic" in e for e in errors)
    assert any("not a counted CVE" in e for e in errors)
    assert any("choose at least one" in e for e in errors)


def test_planner_api_save_plan_and_roles(stored_db):
    saved = body(planner_api.save_options(OWNER, [PATCH_WEB, PATCH_VPN, MFA]))
    assert saved["ok"] and saved["options"][0]["cost_inr"] == 40000
    listed = body(planner_api.options(VIEWER))
    assert [o["name"] for o in listed["options"]] == ["Patch Log4j on the portal", "Patch the VPN", "MFA for everyone"]
    assert {"asset_id": "EIS-WEB-01", "asset_name": "Logistics Customer Portal", "cve_id": "CVE-2021-44228",
            "label": "hand-typed"} in listed["choices"]["cves"]
    first, again = body(planner_api.make_plan(VIEWER, "1,00,000")), body(planner_api.make_plan(VIEWER, "100000"))
    assert first == again and first["ok"] and first["spent_inr"] <= 100_000
    assert body(planner_api.make_plan(VIEWER, "lots"))["errors"] == ["budget (lots) is not a number"]
    with pytest.raises(HTTPException) as refused:
        planner_api.save_options(VIEWER, [PATCH_WEB])
    assert refused.value.status_code == 403
