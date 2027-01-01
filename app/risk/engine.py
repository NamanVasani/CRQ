"""The FAIR-style Monte Carlo risk calculation.

Duplicate or reordered CVEs (R01) cannot change results since S1-T6 (asset_cve_labels). Company totals
use portfolio_summary over the same simulated years (R08, S1-T7). Zero amounts (R02) and negative or
non-finite amounts (R03) are handled since S1-T5: zero gives zero loss; invalid amounts are
rejected with a ValueError instead of producing impossible losses.

Since S2-T1 the loss is the asset's own ₹ range (low / likely / high) instead of one US-dollar
number with fixed 0.25x / 2.5x multipliers. An asset with no estimate yet (all three None) has zero
loss; the data-quality panel (S2-T5) shows it as missing.

RISK-T2 (λ rule v2 + turnover cap):
- each simulated year an asset is broken into AT MOST ONCE, with chance 1 - e^(-λ) (no Poisson count);
- loss_cap (₹ or None): when the turnover band is known, the most one incident may cost. Each simulated
  incident (primary + follow-on) is cut at the cap, so no simulated year of one asset ever loses more than
  the cap; the random years are the same with and without it, so the cap can only lower a year's loss. Stored amounts are never changed; the cap applies only while calculating.
"""
import hashlib
import json
import math

import numpy as np

from app.config import ITERATIONS
from app.db.models import asset_cve_labels
from app.risk.lambda_rule import LABEL_WEIGHT, annual_probability, asset_lambda


# Secondary loss (fines, lost customers, clean-up) per attack, as shares of the severity-scaled likely loss:
# low 10%, likely 40%, high 120%. CRQ default carried over from the original demo (shown in the explain panel, S4-T7).
SECONDARY_SHARE = (0.1, 0.4, 1.2)


def severity_scale(cvss_scores):
    """0.75 + highest CVSS / 20 (0.75 to 1.25); with no known score the neutral 5.0 is used (= 1.0). A real 0.0 counts."""
    return 0.75 + (max(cvss_scores, default=5.0) / 20)


def pert_mean(low, likely, high):
    """The average of a PERT distribution: (low + 4 × likely + high) / 6."""
    return (low + 4 * likely + high) / 6


def pert(rng, low, likely, high, size):
    """Random loss amounts from a PERT distribution over (low, likely, high).

    The amounts must be finite, not negative, and ordered low <= likely <= high.
    When all three are equal (including 0) every sample is exactly that amount.
    """
    values = (low, likely, high)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
        raise ValueError(f"PERT amounts must be finite numbers, got {values}")
    if low < 0:
        raise ValueError(f"PERT amounts must not be negative, got {values}")
    if not low <= likely <= high:
        raise ValueError(f"PERT amounts must satisfy low <= likely <= high, got {values}")
    span = high - low
    if span == 0:
        return np.full(size, float(low))
    alpha = 1 + 4 * (likely - low) / span
    beta = 1 + 4 * (high - likely) / span
    return low + rng.beta(alpha, beta, size) * span


def loss_range(asset):
    """The asset's (low, likely, high) ₹ loss, checked. No estimate at all gives (0, 0, 0)."""
    values = (asset.loss_low_inr, asset.loss_likely_inr, asset.loss_high_inr)
    if all(value is None for value in values):
        return 0.0, 0.0, 0.0
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError(f"Asset {asset.id}: loss amounts must be finite ₹ amounts of 0 or more, got {values!r}")
    if not values[0] <= values[1] <= values[2]:
        raise ValueError(f"Asset {asset.id}: loss amounts must satisfy low <= likely <= high, got {values!r}")
    return tuple(float(value) for value in values)


def check_cap(cap):
    if cap is None:
        return None
    if isinstance(cap, bool) or not isinstance(cap, (int, float)) or not math.isfinite(cap) or cap < 0:
        raise ValueError(f"loss cap must be a finite ₹ amount of 0 or more, got {cap!r}")
    return float(cap)


def simulate_annual_losses(asset, intel, risk_multiplier=1.0, controls=None, seed=0, iterations=ITERATIONS, loss_cap=None):
    """Simulate ITERATIONS years for one asset, on its own (no shared incidents). Returns (factors, annual_loss)."""
    factors, incident, rolls = simulate_asset_parts(asset, intel, risk_multiplier, controls, seed, iterations, loss_cap)
    return factors, (rolls < factors["probability"]) * incident


def simulate_asset_parts(asset, intel, risk_multiplier=1.0, controls=None, seed=0, iterations=ITERATIONS, loss_cap=None,
                         explain=True):
    """Simulate ITERATIONS years for one asset, in parts: (factors, cost of a hit per year, own 0-1 roll per year).

    The asset is hit in a year when its roll is below factors["probability"]. RISK-T4 (app.risk.shared) may
    replace some rolls with a group's shared roll; on its own, the result is exactly as before.

    Returns (factors, annual_loss): the TEF / vulnerability / LEF used, and one total loss per
    simulated year. The random seed comes from the asset and its inputs, so the same inputs always
    give exactly the same years; summaries, curves and the portfolio all use these same samples.
    seed (S4-T4) and iterations (S4-T5) join the fingerprint only when not the defaults, so the
    everyday numbers stay exactly as they were.
    """
    loss_cap = check_cap(loss_cap)
    low, likely, high = loss_range(asset)
    labels = asset_cve_labels(asset)
    cves = list(labels)   # the same CVEs as asset_cves(asset), already sorted
    rate = asset_lambda(asset, labels, intel, risk_multiplier, controls, explain)   # S4-T1 λ rule; S4-T3 controls
    tef, vulnerability, lef = rate["tef"], rate["vulnerability"], rate["lef"]

    # Unknown CVSS (None) is left out; with no known score the neutral 5.0 is used. A real 0.0 counts.
    cvss_scores = [intel[cve].cvss for cve in cves if cve in intel and intel[cve].cvss is not None]
    scale = severity_scale(cvss_scores)
    inputs = (risk_multiplier, [(cve, intel[cve].epss, intel[cve].cvss, intel[cve].kev) for cve in cves if cve in intel])
    # S4-T1 inputs join the fingerprint only when they differ from before, so unchanged assets keep their old years.
    extra = {cve: label for cve, label in labels.items() if LABEL_WEIGHT[label] != 1.0}
    # merge-habits: protections (controls) are NOT part of the seed either: with and without one the same random years
    # are used, so ticking a protection can only lower the figure and unticking it restores it exactly (it used to
    # draw new years, and that luck could even raise the figure)
    if extra or rate["override"] is not None:
        inputs += (extra, rate["override"])
    if rate.get("impact", 1.0) != 1.0 or rate.get("version_needed"):
        # merge-habits: whether the DoS share applies is in the seed, not its value (it moves with protections)
        inputs += ({"impact": True, "version_needed": rate.get("version_needed")},)
    if rate.get("eol"):
        inputs += ({"eol": rate["eol"]},)   # R1-A: only assets with out-of-support software get new years
    if seed or iterations != ITERATIONS:
        inputs += ({"seed": seed, "iterations": iterations},)
    # The turnover cap is NOT part of the seed: with and without it the same random years are used, so the cap
    # can only lower a year's loss, never change it by luck (common random numbers).
    fingerprint = json.dumps(inputs)
    seed = int(hashlib.sha256((asset.id + fingerprint).encode()).hexdigest()[:16], 16)
    rng = np.random.default_rng(seed)
    primary = pert(rng, low * scale, likely * scale, high * scale, iterations)
    impact = likely * scale
    secondary = pert(rng, *(impact * share for share in SECONDARY_SHARE), iterations)
    incident = (primary + secondary) * rate.get("impact", 1.0)   # v3: downtime-only (DoS) risk costs less per hit
    if loss_cap is not None:
        incident = np.minimum(incident, loss_cap)
    probability = annual_probability(lef)   # λ rule v2: at most one break-in per asset per year
    rolls = rng.random(iterations)
    return {"tef": tef, "vulnerability": vulnerability, "lef": lef, "probability": probability, "lambda": rate,
            "loss_cap": loss_cap}, incident, rolls


def mc_error(annual_loss):
    """± for the ALE (S4-T5): how much the average could wobble just from randomness.

    95% Monte Carlo error = 1.96 × standard deviation / √(number of simulated years). It shrinks
    with more years: 100,000 years give about √10 ≈ 3.2 times less wobble than 10,000."""
    n = len(annual_loss)
    return float(1.96 * np.std(annual_loss) / np.sqrt(n)) if n > 1 else 0.0


def summarize_losses(annual_loss):
    """ALE (mean) with its ± Monte Carlo error, P50, P95 and the loss exceedance curve, all from the same simulated years."""
    percentiles = np.percentile(annual_loss, np.arange(0, 101, 10))
    curve = [
        {"loss_inr": round(float(loss), 2), "probability": round(float(np.mean(annual_loss > loss)), 4)}
        for loss in percentiles
    ]
    return {
        "ale": round(float(annual_loss.mean()), 2),
        "ale_error": round(mc_error(annual_loss), 2),
        "p50": round(float(np.percentile(annual_loss, 50)), 2),
        "p95": round(float(np.percentile(annual_loss, 95)), 2),
        "curve": curve,
    }


def quantify_risk(asset, intel, risk_multiplier=1.0, controls=None, loss_cap=None):
    factors, annual_loss = simulate_annual_losses(asset, intel, risk_multiplier, controls, loss_cap=loss_cap)
    return {
        **summarize_losses(annual_loss),
        "tef": round(factors["tef"], 4),
        "vulnerability": round(factors["vulnerability"], 4),
        "lef": round(factors["lef"], 4),
        "lambda": factors["lambda"],
    }


def cap_years(total, cap):
    """RISK-T3: cut every simulated year's company total at the company-wide cap (None: unchanged).
    Returns (capped years, share of years that were cut)."""
    cap = check_cap(cap)
    total = np.asarray(total, dtype=float)
    if cap is None:
        return total, 0.0
    return np.minimum(total, cap), float(np.mean(total > cap)) if len(total) else 0.0


def company_summary(year_losses, cap):
    """Everything together for the owner: yearly totals (assets + scenarios) capped at the company cap, summarised.

    likely_low / likely_high = P25 / P75 ("most years land in this range"); bad_year = P95 (1 year in 20 is worse)."""
    total = np.sum(year_losses, axis=0) if len(year_losses) else np.zeros(ITERATIONS)
    capped, share = cap_years(total, cap)
    hit = capped > 0   # fix-8: how often a year has any loss, and what such a year costs on average
    return {**summarize_losses(capped), "uncapped_ale": round(float(np.mean(total)), 2),
            "chance_any": round(float(np.mean(hit)), 4) if len(capped) else 0.0,
            "loss_when_hit": round(float(np.mean(capped[hit])), 2) if hit.any() else 0.0,
            "p25": round(float(np.percentile(capped, 25)), 2), "p75": round(float(np.percentile(capped, 75)), 2),
            "company_cap": check_cap(cap), "capped_share": round(share, 4)}


def company_ale(year_losses, cap):
    """Only the average of company_summary (its "ale", to the paisa), for callers that compare many variants."""
    total = np.sum(year_losses, axis=0) if len(year_losses) else np.zeros(ITERATIONS)
    return round(float(cap_years(total, cap)[0].mean()), 2)


def portfolio_summary(annual_losses):
    """Company-wide results: add every asset's loss inside each simulated year, then summarise.

    Percentiles such as P95 cannot be added across assets (R08, fixed in S1-T7); yearly losses can.
    Year i of one asset is paired with year i of another; since RISK-T4 callers pass years with shared incidents
    (app.risk.shared), so assets in the same group can be hit in the same year.
    """
    total = np.sum(annual_losses, axis=0) if annual_losses else np.zeros(ITERATIONS)
    return summarize_losses(total)
