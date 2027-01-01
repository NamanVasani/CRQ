"""Non-CVE scenarios (S4-T2): phishing, ransomware, stolen credentials, misconfiguration, supplier breach, and
(R1-B) payment fraud: a fake "our bank details changed" email or a UPI trick, the most common money loss of Indian SMEs.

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

R1-B (scenarios-v3): the starter defaults are for a typical business (about 10 people, ₹3 crore turnover). They are
now scaled to the owner's business before use, with every factor read from app/calibration_sources.json:
- how often (λ): × (people / 10) ^ exponent (per scenario), × the sector's factor, × what the owner entered
  (remote-access tools, NAS box, Windows 10 or older, WhatsApp Business, online payments); all λ factors together
  stay within scale.lambda_factor_range;
- how big (₹): × (turnover / ₹3 crore) ^ 0.7 (within scale.turnover_factor_range), × the sector's factor, × the
  records factor (customer / patient records held) for data incidents. The turnover caps still apply on top.
The scale is worked out once per calculation (business_scale) and stored with a saved check ("scenario_scale"), so a
saved check always replays the same numbers. An owner's own value for a scenario is never scaled.

Real data only: the scenarios are counted ONLY when the owner told CRQ about the business themselves (turnover,
sector, people, records or payments in the business profile, or their own scenario numbers). Without that, every
figure comes from the owner's own systems; assumed business values are never used silently (counted()).
"""
import hashlib
import json
import math

import numpy as np

from app import calibration
from app.config import ITERATIONS
from app.risk.engine import check_cap, pert, summarize_losses
from app.risk.lambda_rule import annual_probability

SCENARIO_VERSION = "scenarios-v3"   # RISK-T3: at most once a year + turnover cap; R1-B: payment fraud + scaled to the business
PREFIX = "scenario:"

# RISK-T5: λ and ₹ ranges come from app/calibration_sources.json; each is labelled sourced / adjusted / estimate.
DEFAULT_SOURCE = ("CRQ starter default for a small Indian company, calibrated against public reports (Based on: "
                  + calibration.based_on([k for k in calibration.data()["constants"] if k.startswith("scenario.")])
                  + "). Most are adjusted or estimates, not figures quoted directly; see the Sources list. Change it if you know better.")

SCENARIOS = {
    "phishing": {
        "name": "Phishing", "what": "a fake email or message tricks staff into clicking a link or sharing a password or data",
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
    "payment_fraud": {
        "name": "Payment fraud", "what": "a fake \"our bank details changed\" email, a lookalike supplier address or a UPI / QR "
                                           "trick makes you pay the wrong account",
        "lambda": calibration.value("scenario.payment_fraud.lambda"), "loss": calibration.value("scenario.payment_fraud.loss"),
        "why": "the most common way Indian small businesses lose money to cyber criminals; no hacking needed",
    },
}

LAMBDA_MAX = 365.0

# R1-B: scaling the starter defaults to the owner's business (every number from app/calibration_sources.json)
REFERENCE_EMPLOYEES = calibration.value("scale.reference_employees")
EMPLOYEE_EXPONENT = calibration.value("scale.employee_exponent")
EMPLOYEE_RANGE = calibration.value("scale.employee_factor_range")
TURNOVER_EXPONENT = calibration.value("scale.turnover_exponent")
TURNOVER_RANGE = calibration.value("scale.turnover_factor_range")
SECTOR_FACTORS = calibration.value("scale.sector")
RECORDS_FACTORS = calibration.value("scale.records")
EXPOSURE_FACTORS = calibration.value("scale.exposure")
LAMBDA_RANGE = calibration.value("scale.lambda_factor_range")
TYPICAL_TURNOVER = calibration.value("typical_turnover_inr")
EXPOSURE_WORDS = {"remote_access": "remote-access tool (AnyDesk, TeamViewer, Remote Desktop or VPN)",
                  "nas": "NAS box / network storage", "old_windows": "Windows 10 or older (no more security updates)",
                  "whatsapp_business": "WhatsApp Business", "online_payments": "online payments"}
OLD_WINDOWS = ("xp", "vista", "7", "8", "8.1", "10")


def clamp(value, bounds):
    return min(max(value, bounds[0]), bounds[1])


def exposures_of(assets):
    """R1-B: which risky kinds of system the owner entered. assets: objects with asset_type and software
    (vendor, product, version). Returns a sorted list of EXPOSURE_FACTORS keys."""
    found = set()
    for asset in assets:
        kind = (getattr(asset, "asset_type", "") or "").lower()
        for software in getattr(asset, "software", []) or []:
            product = f"{software.vendor or ''} {software.product or ''}".lower()
            version = (software.version or "").strip().lower()
            if any(word in product for word in ("anydesk", "teamviewer", "remote desktop", "rustdesk")):
                found.add("remote_access")
            if any(word in product for word in ("nas", "synology", "diskstation", "qnap", "qts", "my cloud")):
                found.add("nas")
            if "windows" in product and "server" not in product and version.split(" ")[0] in OLD_WINDOWS:
                found.add("old_windows")
            if "whatsapp" in product:
                found.add("whatsapp_business")
        if kind == "remote access":
            found.add("remote_access")
        if kind in ("nas", "network storage"):
            found.add("nas")
        if kind == "payment gateway":
            found.add("online_payments")
    return sorted(found)


def business_scale(prof=None, exposures=()):
    """{scenario key: {"lambda": x, "loss": y, "why": [plain words]}} for this business profile
    (app.customer.profile.org_profile) and these exposures (exposures_of). Nothing known = every factor 1."""
    from app.customer.profile import rupees, turnover_of
    prof = prof or {}
    employees, sector, records = prof.get("employees"), prof.get("sector"), prof.get("records_band")
    turnover = turnover_of(prof)
    scale = {}
    for key in SCENARIOS:
        lam, loss, why = 1.0, 1.0, []
        if employees:
            factor = clamp((employees / REFERENCE_EMPLOYEES) ** EMPLOYEE_EXPONENT[key], EMPLOYEE_RANGE)
            lam *= factor
            why.append(f"{employees} people: × {factor:.2f} how often")
        if sector in SECTOR_FACTORS and key in SECTOR_FACTORS[sector]:
            how_often, how_big = SECTOR_FACTORS[sector][key]
            lam, loss = lam * how_often, loss * how_big
            why.append(f"your kind of business: × {how_often:g} how often, × {how_big:g} cost")
        for exposure in exposures:
            factor = EXPOSURE_FACTORS.get(exposure, {}).get(key)
            if factor:
                lam *= factor
                why.append(f"{EXPOSURE_WORDS[exposure]}: × {factor:g} how often")
        lam = clamp(lam, LAMBDA_RANGE)
        if turnover is not None:
            factor = clamp((turnover / TYPICAL_TURNOVER) ** TURNOVER_EXPONENT, TURNOVER_RANGE)
            loss *= factor
            why.append(f"turnover about {rupees(turnover)}: × {factor:.2f} cost")
        if records in RECORDS_FACTORS["bands"] and key in RECORDS_FACTORS["scenarios"]:
            factor = RECORDS_FACTORS["bands"][records]
            loss *= factor
            why.append(f"records you keep: × {factor:g} cost")
        scale[key] = {"lambda": round(lam, 4), "loss": round(loss, 4), "why": why}
    return scale


def counted(db, org_id):
    """True when the owner gave business answers themselves, so the scenarios can be scaled to THEIR business."""
    from app.customer.profile import PREFIX as PROFILE_PREFIX, org_profile
    from app.risk.settings import read_settings
    if any(value is not None for value in org_profile(db, org_id).values()):
        return True
    if read_settings(db, org_id, PROFILE_PREFIX).get("payments"):
        return True
    return bool(read_settings(db, org_id, PREFIX))


def counted_keys(inputs):
    """The scenario keys a run counts (every one for runs saved before this rule)."""
    return list(SCENARIOS) if inputs.get("scenarios_counted", True) else []


def org_scale(db, org_id, assets=None):
    """business_scale for one organisation: its profile and the systems it entered (assets: when already read)."""
    from sqlalchemy import select

    from app.customer.profile import org_profile
    from app.db.models import Asset
    if assets is None:
        assets = db.scalars(select(Asset).where(Asset.org_id == org_id)).all()
    return business_scale(org_profile(db, org_id), exposures_of(assets))


def scale_of(inputs):
    """The stored scale of a saved check's inputs ({} for checks saved before R1-B: starter defaults as they were)."""
    return inputs.get("scenario_scale") or {}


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


def scenario_inputs(key, override=None, scale=None):
    """The inputs actually used for one scenario, each marked as default or the user's value.

    scale (R1-B): {"lambda": x, "loss": y, "why": [...]} for this scenario (business_scale); it changes the defaults only."""
    base, override, scale = SCENARIOS[key], override or {}, scale or {}
    low, likely, high = (value * scale.get("loss", 1.0) for value in base["loss"])
    values = {"lambda": base["lambda"] * scale.get("lambda", 1.0), "loss_low": low, "loss_likely": likely, "loss_high": high}
    source = DEFAULT_SOURCE + (" Adjusted to your business: " + "; ".join(scale["why"]) + "." if scale.get("why") else "")
    inputs = {}
    for field, default in values.items():
        mine = field in override
        inputs[field] = {"value": override[field] if mine else round(float(default), 4), "default": round(float(default), 4),
                         "source": "your value" if mine else source, "is_default": not mine}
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


def scenario_results(overrides=None, factors=None, seed=0, iterations=ITERATIONS, keep_losses=False, loss_cap=None, scale=None,
                     include=True):
    """Every scenario's inputs (labelled), its λ, and ALE / P50 / P95; plus their combined total.

    overrides: {key: user values}; factors: {key: {"lambda": x, "loss": y, "applied": [...]}} from controls;
    scale (R1-B): {key: business factors} from business_scale (None = the starter defaults as they are)."""
    overrides, factors, scale = overrides or {}, factors or {}, scale or {}
    items, all_losses = [], []
    for key, base in (SCENARIOS.items() if include else ()):
        inputs = scenario_inputs(key, overrides.get(key), scale.get(key))
        lam, loss, cost, rolls = scenario_parts(key, inputs, factors.get(key), seed, iterations, loss_cap)
        losses = (rolls < annual_probability(lam)) * cost
        summary = summarize_losses(losses)
        item = {"key": key, "name": base["name"], "what": base["what"], "why": base["why"], "inputs": inputs,
                "lambda": round(lam, 4), "probability": round(annual_probability(lam), 4), "loss_used": [round(v, 2) for v in loss],
                "controls": factors.get(key, {}).get("applied", []),
                "ale": summary["ale"], "ale_error": summary["ale_error"], "p50": summary["p50"], "p95": summary["p95"],
                "uses_defaults": all(field["is_default"] for field in inputs.values()),
                "adjusted_for": (scale.get(key) or {}).get("why", [])}
        if keep_losses:
            item["losses"] = losses
            item["parts"] = (annual_probability(lam), cost, rolls)   # RISK-T4: for shared incidents
        items.append(item)
        all_losses.append(losses)
    total = summarize_losses(np.sum(all_losses, axis=0) if all_losses else np.zeros(iterations))
    return {"version": SCENARIO_VERSION, "items": items,
            "total": {"ale": round(sum(item["ale"] for item in items), 2), "ale_error": total["ale_error"],
                      "p50": total["p50"], "p95": total["p95"]},
            "default_source": DEFAULT_SOURCE, "loss_cap": check_cap(loss_cap), "counted": include}
