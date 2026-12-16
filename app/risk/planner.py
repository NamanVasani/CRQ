"""Budget planner (S7-T3): "I have ₹2 lakh, what should I fix first?"

The customer lists FIX OPTIONS: a name, a one-time cost in ₹, and what it fixes:
- "fixes": CVEs on assets ({"asset_id", "cve_id"}): after the fix that CVE no longer counts on that
  asset (it is patched or removed);
- "controls": controls from the questionnaire (S4-T3) that the fix puts in place (answer "yes").

1. Fair comparison (common random numbers). simulate() draws every random number ONCE per asset and
   per scenario, from a seed that depends only on the asset / scenario and the planner seed, never on
   λ. A fix changes λ (how often) or a cost factor, and the same random years are re-used, so a
   difference between "before" and "after" comes from the fix, not from luck.
   - asset break-ins in a year (λ rule v2, RISK-T2): 1 when u > e^(-λ), else 0 (chance 1 - e^(-λ), at most
     once a year) from the SAME uniform number u; scenarios the same since RISK-T3 (was Poisson(λ));
   - an asset's or scenario's incident cost is cut at the turnover cap when the band is known (as in the engine),
     and each simulated year's company total at the company-wide cap (RISK-T3, 100% of turnover);
   - cost of an attack = severity scale × the SAME PERT draw (PERT scales linearly);
   - shared incidents (RISK-T4, planner-v4): the run's shared groups replace some yearly rolls with a group roll
     (app.risk.shared), once per run, so assets in a group are hit in the same years before AND after a fix.
2. Each option alone: reduction = expected loss before − expected loss with only that option.
3. Best set within the budget: 0/1 KNAPSACK (dynamic programming over the exact rupee costs, keeping
   only sets that are not beaten on both cost and reduction). It is checked against BRUTE FORCE
   (trying every possible set) in tests/test_planner.py.
4. The knapsack adds the single-option reductions. That is exact when options act on different
   assets and scenarios, but not when they overlap (two fixes for the same CVE, the same control, or
   fixes on the same asset). Overlaps are listed as ASSUMPTIONS, and the chosen set is always
   simulated TOGETHER, so the headline ₹ is the real combined effect, never the plain sum.

Every number is explained: per option, per asset (before / after / change) and the list of
assumptions. Results are reproducible: the same inputs, options and budget give the same answer.
"""
import copy
import hashlib
import json
import math
from itertools import combinations
from types import SimpleNamespace

import numpy as np

from app.config import ITERATIONS
from app.inventory.validation import parse_amount
from app.risk import controls as control_model
from app.risk import scenarios as scenario_model
from app.risk import shared as shared_model
from app.risk.engine import SECONDARY_SHARE, pert, severity_scale
from app.risk.lambda_rule import asset_lambda
from app.risk.snapshot import engine_asset, inputs_company_cap, inputs_groups, inputs_loss_cap

PLANNER_VERSION = "planner-v4"   # RISK-T2: λ rule v2 + turnover cap; RISK-T3: scenarios + company cap; RISK-T4: shared incidents
SETTING_KEY = "planner:options"
PLANNER_SEED = 7
MAX_OPTIONS = 30
MAX_NAME = 120
MAX_TARGETS = 200


def _rng(*parts):
    return np.random.default_rng(int(hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16], 16))


def poisson_counts(uniforms, lam):
    """Attacks per simulated year: the Poisson(λ) value for each fixed uniform number (inverse CDF).

    A smaller λ never gives more attacks for the same u, which keeps the comparison fair."""
    counts = np.zeros(len(uniforms), dtype=np.int64)
    if lam <= 0:
        return counts
    k, pmf = 0, math.exp(-lam)
    cdf = pmf
    remaining = uniforms > cdf
    while remaining.any() and k < 10_000:
        counts[remaining] += 1
        k += 1
        pmf *= lam / k
        cdf += pmf
        remaining &= uniforms > cdf
        if pmf == 0 and cdf >= 1 - 1e-15:
            break
    return counts


def breach_counts(uniforms, lam):
    """λ rule v2: 1 break-in in the years where u > e^(-λ) (chance 1 - e^(-λ)), else 0. A smaller λ never adds one."""
    return (uniforms > math.exp(-max(0.0, lam))).astype(np.int64)


class Draws:
    """The random numbers of one planner run, drawn once and reused for every option."""

    def __init__(self, seed=PLANNER_SEED, iterations=ITERATIONS):
        self.seed, self.iterations, self.cache = seed, iterations, {}

    def asset(self, item):
        key = ("asset", item["id"], item["loss_low_inr"], item["loss_likely_inr"], item["loss_high_inr"])
        if key not in self.cache:
            rng = _rng("asset", item["id"], self.seed, self.iterations)
            low, likely, high = (item[f] if item[f] is not None else 0.0 for f in ("loss_low_inr", "loss_likely_inr", "loss_high_inr"))
            if item["loss_likely_inr"] is None:
                low = likely = high = 0.0
            primary = pert(rng, low, likely, high, self.iterations)
            secondary = pert(rng, *(likely * share for share in SECONDARY_SHARE), self.iterations)
            self.cache[key] = (rng.random(self.iterations), primary + secondary)
        return self.cache[key]

    def shared(self, inputs):
        """{asset id / "scenario:<key>": yearly rolls} after shared incidents (RISK-T4). Fixes change λ or costs,
        never these rolls, so before and after use the same lined-up years."""
        own = {item["id"]: self.asset(item)[0] for item in inputs["assets"]}
        for key in scenario_model.counted_keys(inputs):
            values = scenario_model.scenario_inputs(key, inputs["scenarios"].get(key), scenario_model.scale_of(inputs).get(key))
            own[shared_model.scenario_member(key)] = self.scenario(
                key, *(values[f]["value"] for f in ("loss_low", "loss_likely", "loss_high")))[0]
        return shared_model.shared_uniforms(own, inputs_groups(inputs), self.seed, self.iterations)

    def scenario(self, key, low, likely, high):
        cache_key = ("scenario", key, low, likely, high)
        if cache_key not in self.cache:
            rng = _rng("scenario", key, self.seed, self.iterations)
            self.cache[cache_key] = (rng.random(self.iterations), pert(rng, low, likely, high, self.iterations))
        return self.cache[cache_key]


def apply_options(inputs, options):
    """A copy of the snapshot inputs (app.risk.snapshot.collect_inputs) with these options done."""
    changed = copy.deepcopy(inputs)
    assets = {item["id"]: item for item in changed["assets"]}
    answers = dict(changed["controls"].get("answers", {}))
    for option in options:
        for fix in option["fixes"]:
            item = assets.get(fix["asset_id"])
            if item is not None:
                item["cves"].pop(fix["cve_id"], None)
        for control in option["controls"]:
            answers[control] = True
    changed["controls"] = {**changed["controls"], "answers": answers}
    return changed


def simulate(inputs, draws, keep_years=False):
    """{"assets": {id: ALE}, "scenarios": {key: ALE}, "total": ALE} for these inputs, with the fixed draws.
    keep_years=True also returns "years": the company's loss in every simulated year (for the loss chart)."""
    intel = {cve: SimpleNamespace(**values) for cve, values in inputs["intel"].items()}
    factors = control_model.control_factors(inputs["controls"])
    assets, everything = {}, np.zeros(draws.iterations)
    cap = inputs_loss_cap(inputs)
    rolls = draws.shared(inputs)
    for item in inputs["assets"]:
        engine_item = engine_asset(item)
        rate = asset_lambda(engine_item, item["cves"], intel, controls=factors.get("cve"))
        scale = severity_scale([intel[c].cvss for c in item["cves"] if c in intel and intel[c].cvss is not None])
        _, cost = draws.asset(item)
        uniforms = rolls[item["id"]]
        cost = cost * scale * rate.get("impact", 1.0)
        incident = cost if cap is None else np.minimum(cost, cap)
        losses = breach_counts(uniforms, rate["lef"]) * incident
        assets[item["id"]] = float(losses.mean())
        everything += losses
    scenarios = {}
    for key in scenario_model.counted_keys(inputs):
        values = scenario_model.scenario_inputs(key, inputs["scenarios"].get(key), scenario_model.scale_of(inputs).get(key))
        factor = factors.get(key, {})
        lam = values["lambda"]["value"] * factor.get("lambda", 1.0)
        _, cost = draws.scenario(key, *(values[f]["value"] for f in ("loss_low", "loss_likely", "loss_high")))
        uniforms = rolls[shared_model.scenario_member(key)]
        cost = cost * factor.get("loss", 1.0)
        losses = breach_counts(uniforms, lam) * (cost if cap is None else np.minimum(cost, cap))
        scenarios[key] = float(losses.mean())
        everything += losses
    company_cap = inputs_company_cap(inputs)
    if company_cap is not None:
        everything = np.minimum(everything, company_cap)
    result = {"assets": assets, "scenarios": scenarios, "total": float(everything.mean()),
              "p95": float(np.percentile(everything, 95))}
    if keep_years:
        result["years"] = everything
    return result


# ---------- choosing the best set ----------
def knapsack(items, budget):
    """Exact 0/1 knapsack. items: [(cost, value)] with whole-rupee costs. Returns (chosen indexes, cost, value).

    Keeps a list of (cost, value, indexes) where no set is beaten by another that costs no more and
    saves at least as much. Ties: the higher value, then the lower cost, then the earlier options."""
    front = [(0, 0.0, ())]
    for index, (cost, value) in enumerate(items):
        if value <= 0 or cost > budget:
            continue
        grown = [(c + cost, round(v + value, 6), chosen + (index,)) for c, v, chosen in front if c + cost <= budget]
        merged = sorted(front + grown, key=lambda s: (s[0], -s[1], s[2]))
        front, best = [], -1.0
        for state in merged:
            if state[1] > best:
                front.append(state)
                best = state[1]
    cost, value, chosen = max(front, key=lambda s: (s[1], -s[0], tuple(-i for i in s[2])))
    return list(chosen), cost, value


def brute_force(items, budget):
    """Try every set (2^n). Used to check the knapsack on small cases."""
    best = ((), 0, 0.0)
    for size in range(1, len(items) + 1):
        for chosen in combinations(range(len(items)), size):
            cost = sum(items[i][0] for i in chosen)
            value = round(sum(items[i][1] for i in chosen), 6)
            if cost <= budget and (value > best[2] or (value == best[2] and cost < best[1])):
                best = (chosen, cost, value)
    return list(best[0]), best[1], best[2]


# ---------- options ----------
def check_options(items, inputs):
    """Validate the customer's fix options. Returns (clean options, errors)."""
    if not isinstance(items, list) or len(items) > MAX_OPTIONS:
        return [], [f"send a list of at most {MAX_OPTIONS} fix options"]
    counted = {(item["id"], cve) for item in inputs["assets"] for cve in item["cves"]}
    errors, clean, names = [], [], set()
    for number, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            errors.append(f"option {number}: send it as a JSON object")
            continue
        name = str(item.get("name") or "").strip()
        problems = []
        if not name or len(name) > MAX_NAME:
            problems.append(f"name must be 1 to {MAX_NAME} characters")
        elif name.lower() in names:
            problems.append(f"\"{name}\" is listed twice")
        cost = parse_amount("cost", item.get("cost_inr"), problems)
        if cost is None and not problems:
            problems.append("cost is missing (your estimate in ₹; 0 is allowed)")
        fixes, controls = item.get("fixes") or [], item.get("controls") or []
        if not isinstance(fixes, list) or not isinstance(controls, list) or len(fixes) > MAX_TARGETS:
            problems.append("fixes and controls must be lists")
            fixes, controls = [], []
        clean_fixes = []
        for fix in fixes:
            pair = (str((fix or {}).get("asset_id", "")), str((fix or {}).get("cve_id", ""))) if isinstance(fix, dict) else ("", "")
            if pair not in counted:
                problems.append(f"{pair[1] or '?'} on {pair[0] or '?'} is not a counted CVE of your assets")
            elif {"asset_id": pair[0], "cve_id": pair[1]} not in clean_fixes:
                clean_fixes.append({"asset_id": pair[0], "cve_id": pair[1]})
        for control in controls:
            if control not in control_model.CONTROLS:
                problems.append(f"unknown control: {control}")
        if not clean_fixes and not controls and not problems:
            problems.append("choose at least one CVE to fix or one control to add")
        errors += [f"option {number} ({name or 'no name'}): {p}" for p in problems]
        if not problems:
            names.add(name.lower())
            clean.append({"name": name, "cost_inr": round(cost), "fixes": clean_fixes,
                          "controls": sorted(set(controls))})
    return clean, errors


def overlaps(options, inputs):
    """Plain-words notes about options whose savings don't simply add up."""
    notes = []
    already = {control for control, yes in inputs["controls"].get("answers", {}).items() if yes}
    overridden = {item["id"] for item in inputs["assets"] if item.get("lambda_override") is not None}
    for one, two in combinations(options, 2):
        same_cves = {(f["asset_id"], f["cve_id"]) for f in one["fixes"]} & {(f["asset_id"], f["cve_id"]) for f in two["fixes"]}
        same_controls = set(one["controls"]) & set(two["controls"])
        same_assets = {f["asset_id"] for f in one["fixes"]} & {f["asset_id"] for f in two["fixes"]}
        if same_cves:
            notes.append(f"\"{one['name']}\" and \"{two['name']}\" overlap: both fix "
                         + ", ".join(f"{cve} on {asset}" for asset, cve in sorted(same_cves)) + ". Together they save less than the sum.")
        if same_controls:
            notes.append(f"\"{one['name']}\" and \"{two['name']}\" overlap: both add the {', '.join(sorted(same_controls))} control.")
        if same_assets and not same_cves:
            notes.append(f"\"{one['name']}\" and \"{two['name']}\" both change {', '.join(sorted(same_assets))}; "
                         "their savings interact (the λ rule combines CVEs), so they don't add up exactly.")
    cve_controls = {c for c, spec in control_model.CONTROLS.items() if any(e[0] == "cve" for e in spec["effects"])}
    for option in options:
        if option["fixes"] and any(o is not option and set(o["controls"]) & cve_controls for o in options):
            notes.append(f"\"{option['name']}\" fixes CVEs while another option adds a control that lowers all CVE risk; "
                         "each one's saving is smaller when both are done.")
            break
    for option in options:
        done = set(option["controls"]) & already
        if done:
            notes.append(f"\"{option['name']}\": you already answered \"yes\" for {', '.join(sorted(done))}, so that part saves nothing.")
        hit = {f["asset_id"] for f in option["fixes"]} & overridden
        if hit:
            notes.append(f"\"{option['name']}\": {', '.join(sorted(hit))} has your own λ override, so fixing its CVEs "
                         "doesn't change its risk until you clear the override.")
    return notes


def rupees(value):
    from app.risk.explain import rupees as fmt
    return fmt(value)


def plan(inputs, options, budget, seed=PLANNER_SEED, iterations=ITERATIONS):
    """The best set of options within the budget, with every number explained."""
    draws = Draws(seed, iterations)
    before = simulate(inputs, draws)
    singles = []
    for option in options:
        after = simulate(apply_options(inputs, [option]), draws)
        reduction = round(before["total"] - after["total"], 2)
        singles.append({**option, "reduction_alone": reduction,
                        "per_rupee": round(reduction / option["cost_inr"], 3) if option["cost_inr"] else None,
                        "payback_years": round(option["cost_inr"] / reduction, 2) if reduction > 0 else None})
    chosen, spent, summed = knapsack([(o["cost_inr"], o["reduction_alone"]) for o in singles], budget)
    picked = [options[i] for i in chosen]
    together = simulate(apply_options(inputs, picked), draws)
    reduction = round(before["total"] - together["total"], 2)
    names = {item["id"]: item["name"] for item in inputs["assets"]}
    per_asset = [{"id": asset_id, "name": names[asset_id], "before": round(value, 2),
                  "after": round(together["assets"][asset_id], 2), "change": round(together["assets"][asset_id] - value, 2)}
                 for asset_id, value in before["assets"].items()]
    per_asset.sort(key=lambda row: row["change"])
    per_scenario = [{"key": key, "before": round(value, 2), "after": round(together["scenarios"][key], 2),
                     "change": round(together["scenarios"][key] - value, 2)} for key, value in before["scenarios"].items()]
    notes = overlaps(options, inputs)
    useless = [o["name"] for o in singles if o["reduction_alone"] <= 0]
    assumptions = [
        "Before and after use the same random numbers (common random numbers), so the difference comes from the fixes, not from luck.",
        "Fixing a CVE means it no longer counts on that asset (patched or removed). A control means answering \"yes\" with its labelled factors.",
        "Costs are your own one-time estimates; savings are expected loss per year. Payback = cost ÷ yearly saving.",
        f"The best set is a 0/1 knapsack on each option's saving alone (checked against trying every set). "
        f"The chosen set is then simulated together: {rupees(reduction)} together vs {rupees(summed)} if the separate savings simply added up.",
        "Planner figures use their own fixed random years, so they can differ from the dashboard by the usual random wobble (±).",
    ] + notes + ([f"These options save nothing on their own, so they are never picked: {', '.join(useless)}."] if useless else [])
    left_out = [o["name"] for i, o in enumerate(options) if i not in chosen and o["cost_inr"] > budget]
    if left_out:
        assumptions.append(f"Too expensive for this budget on their own: {', '.join(left_out)}.")
    headline = (f"Spend {rupees(spent)} → reduce expected loss by {rupees(reduction)} a year"
                if chosen else "No option fits the budget and lowers the risk.")
    return {"version": PLANNER_VERSION, "budget_inr": budget, "seed": seed, "iterations": iterations,
            "headline": headline, "chosen": [singles[i] for i in chosen], "spent_inr": spent,
            "before": {"ale": round(before["total"], 2), "p95": round(before["p95"], 2)},
            "after": {"ale": round(together["total"], 2), "p95": round(together["p95"], 2)},
            "reduction": reduction, "sum_of_separate_savings": round(summed, 2),
            "options": singles, "per_asset": per_asset, "per_scenario": per_scenario,
            "method": "0/1 knapsack (dynamic programming), verified against brute force on small cases",
            "assumptions": assumptions}
