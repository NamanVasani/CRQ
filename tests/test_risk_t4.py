"""RISK-T4: shared incidents (docs/evidence/RISK/RISK-T4-shared-incidents.md, app/risk/shared.py).

1. Each member's own yearly chance and cost are unchanged (marginals); only how years line up changes.
2. No groups (or strength 0) gives exactly the old independent numbers, bit for bit.
3. Positive dependence: the company's worst years (average of the worst 5%, "tail average") and the spread never
   go down. P95 itself CAN go down for rare losses; that is shown and documented, not hidden.
4. Caps still hold; deterministic with the seed; a bigger strength only adds shared years.
5. Groups are found automatically (same product, inside the network, remote access) and can be tuned (API).
"""
import json
from types import SimpleNamespace

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import app.api.risk as risk_api
import app.services.assessment as assessment
from app.risk import planner, shared, snapshot
from app.risk.engine import company_summary
from tests.fake_request import ANALYST, OWNER

pytestmark = pytest.mark.usefixtures("scenarios_counted")   # real data only: these test the scenarios


N = 20_000


def body(response):
    return (200, response) if isinstance(response, dict) else (response.status_code, json.loads(response.body))


def make_parts(chances, costs, n=N, seed=0):
    rng = np.random.default_rng(seed)
    return {f"A{i}": (p, np.full(n, float(c)), rng.random(n)) for i, (p, c) in enumerate(zip(chances, costs))}


def group(members, strength, key="network"):
    return [{"key": key, "kind": "network", "name": key, "why": "test", "strength": strength, "members": members,
             "member_names": members}]


def tail_average(total, share=0.05):
    worst = np.sort(total)[-max(1, int(len(total) * share)):]
    return float(worst.mean())


member_lists = st.lists(st.tuples(st.floats(0.01, 0.99), st.floats(1, 1e7)), min_size=2, max_size=6)


# ---------- 1. marginals ----------
@settings(max_examples=40, deadline=None)
@given(member_lists, st.floats(0, 1), st.integers(0, 2**31 - 1))
def test_each_member_keeps_its_own_chance_and_expected_loss(members, strength, seed):
    chances, costs = zip(*members)
    parts = make_parts(chances, costs, seed=seed % 1000)
    alone = shared.combine(parts, [])
    together = shared.combine(parts, group(list(parts), strength), seed=seed)
    for name, (p, cost, _) in parts.items():
        hit_rate = float(np.mean(together[name] > 0))
        assert abs(hit_rate - p) < 4.5 * np.sqrt(p * (1 - p) / N) + 1e-9          # same chance, within random wobble
        assert set(np.unique(together[name])) <= {0.0, cost[0]}                    # at most one hit a year, same cost
        assert abs(together[name].mean() - alone[name].mean()) <= 6.5 * np.sqrt(p * (1 - p) / N) * cost[0] + 1e-6


def test_shared_rolls_stay_fair():
    rolls = shared.shared_uniforms({"a": np.random.default_rng(1).random(N), "b": np.random.default_rng(2).random(N)},
                                   group(["a", "b"], 0.7))
    for values in rolls.values():
        assert 0 <= values.min() and values.max() < 1
        assert abs(values.mean() - 0.5) < 0.01 and abs(np.mean(values < 0.1) - 0.1) < 0.01


# ---------- 2. old numbers kept ----------
def test_no_groups_or_zero_strength_is_exactly_independent():
    parts = make_parts([0.3, 0.6, 0.05], [1e5, 2e5, 3e6])
    alone = {m: (rolls < p) * cost for m, (p, cost, rolls) in parts.items()}
    for groups in ([], group(list(parts), 0.0)):
        result = shared.combine(parts, groups)
        assert all(np.array_equal(result[m], alone[m]) for m in parts)


def test_old_snapshot_inputs_rerun_unchanged(stored_db):
    """Runs saved before RISK-T4 have no "shared" inputs: they re-run as independent, so Re-check still matches."""
    with assessment.Session(stored_db) as db:
        inputs = json.loads(json.dumps(snapshot.collect_inputs(db, 1)))
    assert inputs["shared"]["groups"], "the demo company has internal systems, so a network group"
    old = {k: v for k, v in inputs.items() if k != "shared"}
    zero = json.loads(json.dumps(inputs))
    for g in zero["shared"]["groups"]:
        g["strength"] = 0.0
    assert snapshot.run(old, iterations=10_000) == snapshot.run(zero, iterations=10_000)
    new = snapshot.run(inputs, iterations=10_000)
    assert [a["ale"] for a in new["assets"]] == [a["ale"] for a in snapshot.run(old, iterations=10_000)["assets"]]


# ---------- 3. dependence makes bad years worse, never milder ----------
@settings(max_examples=40, deadline=None)
@given(member_lists, st.floats(0.05, 1), st.integers(0, 2**31 - 1))
def test_shared_incidents_never_soften_the_worst_years(members, strength, seed):
    chances, costs = zip(*members)
    parts = make_parts(chances, costs, seed=seed % 1000)
    alone = sum(shared.combine(parts, []).values())
    together = sum(shared.combine(parts, group(list(parts), strength), seed=seed).values())
    scale = max(costs) * len(costs)
    assert abs(together.mean() - alone.mean()) <= 0.03 * scale + 1e-6                # same average (wobble only)
    assert together.std() >= alone.std() - 0.02 * scale                               # more spread
    assert tail_average(together) >= tail_average(alone) - 0.03 * scale               # worst years at least as bad


def test_p95_can_drop_for_rare_losses_documented():
    """Why the test above checks the tail AVERAGE, not P95: two systems hit in 3% of years each. Independent,
    some loss happens in about 5.9% of years, so P95 = one loss. Fully shared, losses happen in only 3% of years
    (always both), so P95 = ₹0, while the worst years double. P95 is a single point and can move either way."""
    parts = make_parts([0.03, 0.03], [1e6, 1e6], n=200_000)
    alone = sum(shared.combine(parts, []).values())
    together = sum(shared.combine(parts, group(list(parts), 1.0)).values())
    assert np.percentile(alone, 95) == 1e6 and np.percentile(together, 95) == 0
    assert together.max() == 2e6 and tail_average(together) > tail_average(alone)


def test_common_hit_years_grow_with_strength():
    parts = make_parts([0.4, 0.4, 0.4], [1, 1, 1])
    previous = -1
    for strength in (0, 0.25, 0.5, 0.75, 1):
        years = shared.combine(parts, group(list(parts), strength))
        all_hit = int(np.sum(sum(years.values()) == 3))
        assert all_hit >= previous
        previous = all_hit


# ---------- 4. caps and seeds ----------
@settings(max_examples=40, deadline=None)
@given(member_lists, st.floats(0, 1), st.floats(0, 5e7))
def test_caps_still_hold_with_shared_incidents(members, strength, cap):
    chances, costs = zip(*members)
    parts = make_parts(chances, [min(c, cap) for c in costs], n=2_000)   # per-incident cap: cost cut before the roll
    years = shared.combine(parts, group(list(parts), strength))
    assert all(v.max() <= cap + 1e-6 for v in years.values())
    result = company_summary(list(years.values()), cap)
    assert result["p95"] <= cap + 0.01 and result["ale"] <= cap + 0.01 and result["ale"] <= result["uncapped_ale"] + 0.01


def test_deterministic_with_the_seed():
    parts = make_parts([0.2, 0.5, 0.7], [1, 2, 3])
    groups = group(list(parts), 0.5)
    first, second = shared.combine(parts, groups, seed=3), shared.combine(parts, groups, seed=3)
    assert all(np.array_equal(first[m], second[m]) for m in parts)
    other = shared.combine(parts, groups, seed=4)
    assert any(not np.array_equal(first[m], other[m]) for m in parts)
    assert parts["A0"][2] is not None and not np.shares_memory(first["A0"], parts["A0"][2])   # inputs untouched


def test_snapshot_reruns_bit_for_bit(stored_db):
    with assessment.Session(stored_db) as db:
        saved = snapshot.save_snapshot(db, 1)
        assert "shared-v1" in saved["model_version"] and saved["inputs"]["shared"]["version"] == "shared-v1"
        assert snapshot.verify_snapshot(db.get(snapshot.Assessment, saved["id"]))


# ---------- 5. groups ----------
def profile(id, internet, products=(), asset_type="server", name=None):
    return {"id": id, "name": name or id, "asset_type": asset_type, "internet_facing": internet, "products": list(products)}


def test_groups_from_existing_data():
    groups = shared.build_groups([
        profile("WEB1", True, ["apache log4j"]), profile("WEB2", True, ["apache log4j", "nginx"]),
        profile("DB", False, ["postgresql"]), profile("VPN", True, ["citrix netscaler"], "VPN gateway", "Remote Access Gateway"),
        profile("SITE", True, ["nginx"]), profile("CRM", True, ["salesforce"]),
    ])
    keys = {g["key"]: g for g in groups}
    assert list(keys) == ["product:apache log4j", "product:nginx", "network"]   # products first, then network
    assert keys["product:apache log4j"]["members"] == ["WEB1", "WEB2"] and keys["product:apache log4j"]["strength"] == 0.5
    assert keys["network"]["members"] == ["DB", "VPN", "scenario:ransomware", "scenario:stolen_credentials"]
    assert keys["network"]["strength"] == 0.3 and "CRM" not in keys["network"]["members"]
    tuned = shared.build_groups([profile("A", False), profile("B", False)], {"network": 0.0, "product": 1.0})
    assert tuned == []   # strength 0 = no group
    text = shared.describe(groups)
    assert len(text) == 3 and "30% of simulated years" in text[2] and "independent" in shared.describe([])[0]


def test_strength_validation():
    assert shared.check_strength({"network": 0.5, "product": None}) == ({"network": 0.5, "product": None}, [])
    for bad in ({}, {"x": 1}, {"network": 2}, {"network": -0.1}, {"network": True}, {"network": "a"}, [1]):
        assert shared.check_strength(bad)[1], bad


def test_shared_api_and_dashboard(stored_db):
    status, view = body(risk_api.shared(OWNER))
    assert status == 200 and view["version"] == "shared-v1" and view["strength"]["network"]["is_default"]
    assert body(risk_api.set_shared(ANALYST, {"network": 7}))[0] == 422
    _, changed = body(risk_api.set_shared(ANALYST, {"network": 0.8}))
    assert changed["strength"]["network"]["value"] == 0.8 and changed["strength"]["network"]["source"] == "your value"
    data = assessment.dashboard_payload(1)
    assert data["shared"]["strength"]["network"]["value"] == 0.8 and data["shared"]["text"]
    assert data["aggregate_ale"] == round(sum(a["ale"] for a in data["assets"]), 2)   # averages still add up
    _, back = body(risk_api.set_shared(ANALYST, {"network": None}))
    assert back["strength"]["network"]["is_default"]


def test_explain_company_p95_mentions_shared_groups(stored_db):
    from app.risk import explain
    result = explain.explain("company", "", "p95", 1)
    assert any("one incident decides for all of them" in step for step in result["steps"])
    assert any("Shared incidents" in line for line in result["assumptions"])


def test_planner_uses_the_same_shared_years_before_and_after(stored_db):
    with assessment.Session(stored_db) as db:
        inputs = json.loads(json.dumps(snapshot.collect_inputs(db, 1)))
    draws = planner.Draws(iterations=5_000)
    assert planner.simulate(inputs, draws) == planner.simulate(inputs, draws)
    rolls = draws.shared(inputs)
    assert set(rolls) >= {a["id"] for a in inputs["assets"]} | {"scenario:ransomware"}
    assert planner.PLANNER_VERSION == "planner-v4"


def test_asset_profile_reads_products():
    asset = SimpleNamespace(id="X", name="X", asset_type="VPN gateway", internet_facing=1,
                            software=[SimpleNamespace(vendor="Citrix", product="NetScaler ADC"), SimpleNamespace(vendor="", product="")])
    assert shared.asset_profile(asset) == {"id": "X", "name": "X", "asset_type": "VPN gateway", "internet_facing": True,
                                           "products": ["citrix netscaler adc"]}


@pytest.mark.parametrize("words", ["VPN gateway", "Remote Access Gateway", "remote desktop (RDP)"])
def test_remote_access_detection(words):
    assert shared.is_remote_access(words, "") and not shared.is_remote_access("payment gateway", "Billing")
