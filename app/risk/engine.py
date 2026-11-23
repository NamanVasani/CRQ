"""The FAIR-style Monte Carlo risk calculation.

Duplicate or reordered CVEs (R01) cannot change results since S1-T6 (asset_cves). Zero amounts (R02) and negative or
non-finite amounts (R03) are handled since S1-T5: zero gives zero loss; invalid amounts are
rejected with a ValueError instead of producing impossible losses.
"""
import hashlib
import json
import math

import numpy as np

from app.config import ITERATIONS
from app.db.models import asset_cves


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


def validate_business_impact(asset):
    impact = asset.business_impact_usd
    if isinstance(impact, bool) or not isinstance(impact, (int, float)) or not math.isfinite(impact) or impact < 0:
        raise ValueError(
            f"Asset {asset.id}: business_impact_usd must be a finite amount of 0 or more, got {impact!r}"
        )


def quantify_risk(asset, intel, risk_multiplier=1.0):
    validate_business_impact(asset)
    cves = asset_cves(asset)
    scores = [intel[cve].epss for cve in cves if cve in intel]
    vulnerability = float(np.clip(1 - np.prod([1 - score for score in scores]), 0.01, 0.95))
    kev = any(intel[cve].kev for cve in cves if cve in intel)
    tef = {"critical": 1.2, "high": 0.6, "medium": 0.2}[asset.criticality_tier]
    tef *= 1.5 if asset.internet_facing else 1.0
    tef *= 2.5 if kev else 1.0
    tef *= risk_multiplier
    lef = tef * vulnerability

    cvss_scores = [intel[cve].cvss for cve in cves if cve in intel and intel[cve].cvss]
    severity_scale = 0.75 + (max(cvss_scores, default=5.0) / 20)
    impact = asset.business_impact_usd * severity_scale
    fingerprint = json.dumps(
        (risk_multiplier, [(cve, intel[cve].epss, intel[cve].cvss, intel[cve].kev) for cve in cves if cve in intel])
    )
    seed = int(hashlib.sha256((asset.id + fingerprint).encode()).hexdigest()[:16], 16)
    rng = np.random.default_rng(seed)
    primary = pert(rng, impact * 0.25, impact, impact * 2.5, ITERATIONS)
    secondary = pert(rng, impact * 0.1, impact * 0.4, impact * 1.2, ITERATIONS)
    annual_loss = rng.poisson(lef, ITERATIONS) * (primary + secondary)
    percentiles = np.percentile(annual_loss, np.arange(0, 101, 10))
    curve = [
        {"loss_usd": round(float(loss), 2), "probability": round(float(np.mean(annual_loss > loss)), 4)}
        for loss in percentiles
    ]
    return {
        "ale": round(float(annual_loss.mean()), 2),
        "p50": round(float(np.percentile(annual_loss, 50)), 2),
        "p95": round(float(np.percentile(annual_loss, 95)), 2),
        "tef": round(tef, 4),
        "vulnerability": round(vulnerability, 4),
        "lef": round(lef, 4),
        "curve": curve,
    }
