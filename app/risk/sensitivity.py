"""Sensitivity analysis, the tornado chart (S4-T6): which input moves the total expected loss most?

Each input group is moved DOWN to half (× 0.5) and UP by half (× 1.5), one at a time, with
everything else unchanged, and the total ALE (CVE risk + other risks) is re-run from the snapshot
inputs with the same seed. Bars are sorted biggest swing first, so the top bar is "the guess that
matters most": where better data is worth the effort. A control that is in place gets a bar for
"if it were missing".

Bars smaller than the ± of the total are within random wobble (some nudges change the random
numbers), and are marked as such. Always run with at most 10,000 years, so a 100,000-year
snapshot doesn't take minutes.
"""
import copy

from app.risk import controls as control_model
from app.risk import scenarios as scenario_model
from app.risk import snapshot

LOW, HIGH = 0.5, 1.5
MAX_YEARS = 10_000
SENSITIVITY_VERSION = "tornado-v1"


def scaled_assets(inputs, factor, field):
    changed = copy.deepcopy(inputs)
    for item in changed["assets"]:
        if field == "loss":
            for key in ("loss_low_inr", "loss_likely_inr", "loss_high_inr"):
                if item[key] is not None:
                    item[key] *= factor
        elif field == "epss":
            for cve in item["cves"]:
                if cve in changed["intel"]:
                    changed["intel"][cve]["epss"] = min(1.0, inputs["intel"][cve]["epss"] * factor)
    return changed


def scaled_lambda(inputs, base_lambdas, factor):
    """Every asset's λ × factor, through the override (the value the base run actually used)."""
    changed = copy.deepcopy(inputs)
    for item in changed["assets"]:
        item["lambda_override"] = min(365.0, base_lambdas[item["id"]] * factor)
        item["lambda_override_reason"] = "sensitivity nudge"
    return changed


def scaled_scenario(inputs, key, factor, field):
    changed = copy.deepcopy(inputs)
    used = scenario_model.scenario_inputs(key, changed["scenarios"].get(key), scenario_model.scale_of(changed).get(key))
    mine = dict(changed["scenarios"].get(key, {}))
    fields = ("lambda",) if field == "lambda" else ("loss_low", "loss_likely", "loss_high")
    for name in fields:
        mine[name] = min(scenario_model.LAMBDA_MAX, used[name]["value"] * factor) if name == "lambda" else used[name]["value"] * factor
    changed["scenarios"][key] = mine
    return changed


def without_control(inputs, control):
    changed = copy.deepcopy(inputs)
    answers = dict(changed["controls"].get("answers", {}))
    answers[control] = False
    changed["controls"]["answers"] = answers
    return changed


def tornado(inputs, seed=snapshot.DEFAULT_SEED, iterations=MAX_YEARS):
    """{"base", "base_error", "bars": [{"name", "low", "high", "low_label", "high_label", "swing", "within_noise"}]}."""
    years = min(iterations, MAX_YEARS)
    base_run = snapshot.run(inputs, seed, years)
    base, noise = base_run["total"]["ale"], base_run["total"]["ale_error"]

    def total(changed):
        return snapshot.run(changed, seed, years)["total"]["ale"]

    bars = []

    def add(name, low_inputs, high_inputs, low_label="× 0.5", high_label="× 1.5"):
        low = total(low_inputs) if low_inputs is not None else base
        high = total(high_inputs) if high_inputs is not None else base
        swing = abs(high - low)
        bars.append({"name": name, "low": round(low, 2), "high": round(high, 2), "low_label": low_label, "high_label": high_label,
                     "swing": round(swing, 2), "within_noise": swing <= noise})

    if inputs["assets"]:
        lambdas = {a["id"]: a["lambda"] for a in base_run["assets"]}
        add("Loss estimates of your assets (₹ if hit)", scaled_assets(inputs, LOW, "loss"), scaled_assets(inputs, HIGH, "loss"))
        add("How often your assets are hit (λ, all assets)", scaled_lambda(inputs, lambdas, LOW), scaled_lambda(inputs, lambdas, HIGH))
        if inputs["intel"]:
            add("EPSS of your CVEs (chance of exploitation)", scaled_assets(inputs, LOW, "epss"), scaled_assets(inputs, HIGH, "epss"))
    for key, spec in ((k, scenario_model.SCENARIOS[k]) for k in scenario_model.counted_keys(inputs)):
        add(f"{spec['name']}: times per year", scaled_scenario(inputs, key, LOW, "lambda"), scaled_scenario(inputs, key, HIGH, "lambda"))
        add(f"{spec['name']}: loss per incident", scaled_scenario(inputs, key, LOW, "loss"), scaled_scenario(inputs, key, HIGH, "loss"))
    for control, answer in inputs["controls"].get("answers", {}).items():
        if answer and control in control_model.CONTROLS:
            add(f"Control in place: {control.replace('_', ' ')}", None, without_control(inputs, control),
                low_label="in place (now)", high_label="if missing")
    bars.sort(key=lambda bar: bar["swing"], reverse=True)
    return {"version": SENSITIVITY_VERSION, "base": base, "base_error": noise, "years": years, "seed": seed,
            "nudge": "each input moved to × 0.5 and × 1.5, one at a time", "bars": bars}
