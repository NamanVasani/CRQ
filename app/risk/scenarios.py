"""Non-CVE scenarios (S4-T2): phishing, ransomware, stolen credentials, misconfiguration, supplier breach.

Most small-company losses don't start with a software bug, so these are counted too, and shown
SEPARATELY from the CVE risk. Each scenario has:
- λ: how many times per year it is expected to cause a loss, and
- a ₹ loss range (low / likely / high) for one such incident.

The defaults are CRQ's rough starter guesses for a small Indian company. They are guided by what
public reports say about which incidents are most common (e.g. the Verizon DBIR: phishing and stolen
credentials are among the most common ways in; ransomware is common in small-business breaches),
RISK-T5: each λ and ₹ range is now read from app/calibration_sources.json with its basis (sourced /
adjusted / estimate) and report (Cyentia IRIS 2025, Verizon DBIR 2025, …); see docs/calibration.md. The
user can replace any of them (stored in risk_settings as "scenario:<key>").

Simulation (RISK-T3, scenarios-v2): like an asset, each scenario hits AT MOST ONCE a simulated year, with
chance 1 - e^(-λ) (never above 1), and costs PERT(low, likely, high) ₹, cut at loss_cap (the per-incident
turnover cap, 50% of turnover, app.customer.profile.loss_cap) when the turnover band is known. Same number of
simulated years as the CVE risk, with a seed made from the inputs (reproducible). v1 drew a Poisson COUNT.
"""
import hashlib
import json
import math

import numpy as np

from app import calibration
from app.config import ITERATIONS
from app.risk.engine import check_cap, pert, summarize_losses
from app.risk.lambda_rule import annual_probability

SCENARIO_VERSION = "scenarios-v2"   # RISK-T3: at most once a year + turnover cap per incident
PREFIX = "scenario:"

# RISK-T5: λ and ₹ ranges come from app/calibration_sources.json; each is labelled sourced / adjusted / estimate.
DEFAULT_SOURCE = ("CRQ starter default for a small Indian company, calibrated against public reports (Based on: "
                  + calibration.based_on([k for k in calibration.data()["constants"] if k.startswith("scenario.")])
                  + "). Most are adjusted or estimates, not figures quoted directly; see the Sources list. Change it if you know better.")

SCENARIOS = {
    "phishing": {
        "name": "Phishing", "what": "a fake email or message tricks staff into paying, clicking or sharing data",
        "lambda": calibration.value("scenario.phishing.lambda"), "loss": calibration.value("scenario.phishing.loss"),
        "why": "the most common way in for small companies; cheap for attackers to try again and again",
    },
    "ransomware": {
        "name": "Ransomware", "what": "files are locked and a ransom is demanded; work stops until restored",
        "lambda": calibration.value("scenario.ransomware.lambda"), "loss": calibration.value("scenario.ransomware.loss"),
        "why": "rarer than phishing, but one incident can stop the business for days",
    },
    "stolen_credentials": {
        "name": "Stolen password", "what": "an attacker logs in with a leaked or guessed password (email, VPN, cloud)",
        "lambda": calibration.value("scenario.stolen_credentials.lambda"), "loss": calibration.value("scenario.stolen_credentials.loss"),
        "why": "reused and leaked passwords are among the most common ways in",
    },
    "misconfiguration": {
        "name": "Misconfiguration", "what": "a setting mistake exposes data, e.g. a public cloud folder or open admin page",
        "lambda": calibration.value("scenario.misconfiguration.lambda"), "loss": calibration.value("scenario.misconfiguration.loss"),
        "why": "no attacker skill needed; the door is simply left open",
    },
    "supplier_breach": {
        "name": "Supplier breach", "what": "a supplier or software vendor you depend on is hacked, and your data or service suffers",
        "lambda": calibration.value("scenario.supplier_breach.lambda"), "loss": calibration.value("scenario.supplier_breach.loss"),
        "why": "you can't patch someone else's systems; you can only choose and watch suppliers",
    },
}

LAMBDA_MAX = 365.0


def check_override(data):
    """Validate a user's scenario override {"lambda", "loss_low", "loss_likely", "loss_high"} (any subset).

    Returns (clean dict, errors)."""
    if not isinstance(data, dict):
        return {}, ["send a JSON object"]
    clean, errors = {}, []
    for field in ("lambda", "loss_low", "loss_likely", "loss_high"):
        if data.get(field) is None:
            continue
        value = data[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            errors.append(f"{field} must be a number of 0 or more")
        elif field == "lambda" and value > LAMBDA_MAX:
            errors.append(f"lambda must be at most {LAMBDA_MAX:g} per year")
        else:
            clean[field] = float(value)
    if not clean and not errors:
        errors.append("nothing to change: give lambda and/or loss_low, loss_likely, loss_high")
    return clean, errors


def scenario_inputs(key, override=None):
    """The inputs actually used for one scenario, each marked as default or the user's value."""
    base, override = SCENARIOS[key], override or {}
    low, likely, high = base["loss"]
    values = {"lambda": base["lambda"], "loss_low": low, "loss_likely": likely, "loss_high": high}
    inputs = {}
    for field, default in values.items():
        mine = field in override
        inputs[field] = {"value": override[field] if mine else float(default), "default": float(default),
                         "source": "your value" if mine else DEFAULT_SOURCE, "is_default": not mine}
    return inputs


def check_order(inputs):
    low, likely, high = (inputs[f]["value"] for f in ("loss_low", "loss_likely", "loss_high"))
    return [] if low <= likely <= high else [f"loss must satisfy low <= likely <= high, got {low:g}, {likely:g}, {high:g}"]


def simulate_scenario(key, inputs, factors=None, seed=0, iterations=ITERATIONS, loss_cap=None):
    """(used λ, used loss, yearly losses) for one scenario, on its own (no shared incidents)."""
    lam, loss, cost, rolls = scenario_parts(key, inputs, factors, seed, iterations, loss_cap)
    return lam, loss, (rolls < annual_probability(lam)) * cost


def scenario_parts(key, inputs, factors=None, seed=0, iterations=ITERATIONS, loss_cap=None):
    """(used λ, used loss, cost per incident each year, own 0-1 roll each year) for one scenario. factors: {"lambda": x, "loss": y} multipliers (S4-T3).

    loss_cap (₹ or None): the most one incident may cost (turnover cap). Not part of the seed, so it can only lower a year."""
    loss_cap = check_cap(loss_cap)
    factors = factors or {}
    lam = inputs["lambda"]["value"] * factors.get("lambda", 1.0)
    scale = factors.get("loss", 1.0)
    low, likely, high = (inputs[f]["value"] * scale for f in ("loss_low", "loss_likely", "loss_high"))
    # The ₹ amounts are left out of the seed (as in the asset engine), so changing only a loss
    # estimate keeps the same random years: the tornado chart (S4-T6) then shows its pure effect.
    fingerprint = json.dumps([key, lam, seed, iterations])
    rng = np.random.default_rng(int(hashlib.sha256(fingerprint.encode()).hexdigest()[:16], 16))
    cost = pert(rng, low, likely, high, iterations)
    if loss_cap is not None:
        cost = np.minimum(cost, loss_cap)
    rolls = rng.random(iterations)   # hit when roll < 1 - e^(-λ): at most once a year (RISK-T3)
    return lam, (low, likely, high), cost, rolls


def scenario_results(overrides=None, factors=None, seed=0, iterations=ITERATIONS, keep_losses=False, loss_cap=None):
    """Every scenario's inputs (labelled), its λ, and ALE / P50 / P95; plus their combined total.

    overrides: {key: user values}; factors: {key: {"lambda": x, "loss": y, "applied": [...]}} from controls."""
    overrides, factors = overrides or {}, factors or {}
    items, all_losses = [], []
    for key, base in SCENARIOS.items():
        inputs = scenario_inputs(key, overrides.get(key))
        lam, loss, cost, rolls = scenario_parts(key, inputs, factors.get(key), seed, iterations, loss_cap)
        losses = (rolls < annual_probability(lam)) * cost
        summary = summarize_losses(losses)
        item = {"key": key, "name": base["name"], "what": base["what"], "why": base["why"], "inputs": inputs,
                "lambda": round(lam, 4), "probability": round(annual_probability(lam), 4), "loss_used": [round(v, 2) for v in loss],
                "controls": factors.get(key, {}).get("applied", []),
                "ale": summary["ale"], "ale_error": summary["ale_error"], "p50": summary["p50"], "p95": summary["p95"],
                "uses_defaults": all(field["is_default"] for field in inputs.values())}
        if keep_losses:
            item["losses"] = losses
            item["parts"] = (annual_probability(lam), cost, rolls)   # RISK-T4: for shared incidents
        items.append(item)
        all_losses.append(losses)
    total = summarize_losses(np.sum(all_losses, axis=0))
    return {"version": SCENARIO_VERSION, "items": items,
            "total": {"ale": round(sum(item["ale"] for item in items), 2), "ale_error": total["ale_error"],
                      "p50": total["p50"], "p95": total["p95"]},
            "default_source": DEFAULT_SOURCE, "loss_cap": check_cap(loss_cap)}
