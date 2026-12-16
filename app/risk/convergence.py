"""Convergence and ± error (S4-T5): how many simulated years are enough, and how to show the answer honestly.

- format_inr(value, error): "₹12.4 lakh ± 0.2 lakh". The number is rounded to the precision the ±
  allows, so nobody reads false precision into it (₹12,43,817 suggests we know it to the rupee).
- REFERENCE_CASES: fixed inputs for checking the engine. Two have an exact answer worked out by hand
  (λ rule v2: the average loss is (1 - e^-λ) × PERT average, at most one incident a year), one is a small mixed company.
- study(): runs each case with more and more simulated years and reports ALE ± error for each,
  so the curves can be seen to flatten (docs/evidence/S4/S4-T5-convergence.ipynb).
"""
import math

from app.risk import snapshot
from app.risk.lambda_rule import MAX_YEARLY_CHANCE

UNITS = ((1e7, "crore"), (1e5, "lakh"))
SIZES = (1_000, 2_000, 5_000, 10_000, 20_000, 50_000, 100_000)


def format_inr(value, error=None):
    """₹ amount in lakh / crore (Indian style), rounded to what the ± error allows."""
    for size, name in UNITS:
        if value >= size:
            if not error:
                return f"₹{value / size:.1f} {name}"
            decimals = min(3, max(1, -math.floor(math.log10(error / size)))) if error > 0 else 1
            return f"₹{value / size:.{decimals}f} {name} ± {error / size:.{decimals}f} {name}"
    step = 10 ** math.floor(math.log10(error)) if error and error >= 1 else 1
    rounded = round(value / step) * step
    text = f"₹{indian_digits(rounded)}"
    return f"{text} ± {indian_digits(round(error / step) * step)}" if error else text


def indian_digits(number):
    """12345678 → "1,23,45,678" (Indian digit grouping)."""
    digits = str(int(round(number)))
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + groups + [tail])


def case_inputs(assets, scenarios=None, controls=None, cves=None):
    """Snapshot-style inputs (app.risk.snapshot) for a reference case."""
    return {"assets": assets, "intel": cves or {}, "scenarios": scenarios or {}, "controls": controls or {}}


def asset(asset_id, tier, internet, low, likely, high, cves):
    return {"id": asset_id, "name": asset_id, "criticality_tier": tier, "internet_facing": internet,
            "loss_low_inr": low, "loss_likely_inr": likely, "loss_high_inr": high,
            "lambda_override": None, "lambda_override_reason": None, "cves": cves}


# Hand-checked: critical, internet, KEV, EPSS 0.8, CVSS 10, loss ₹1.25L / ₹5L / ₹12.5L.
#   λ = 0.02 (calibration) × 1.2 × 1.5 × 2.5 × 0.8 = 0.072 → yearly chance 6.9%, capped at 3% (λ rule v3);
#   severity scale = 0.75 + 10 / 20 = 1.25
#   primary average   = 1.25 × (1.25L + 4 × 5L + 12.5L) / 6        = ₹7,03,125
#   secondary average = (0.1 + 4 × 0.4 + 1.2) / 6 × 1.25 × 5L       = ₹3,02,083.33
#   v1 (Poisson): ALE = 3.6 × (7,03,125 + 3,02,083.33)               = ₹36,18,750
#   v2 (RISK-T2): ALE = (1 - e^-3.6) × (7,03,125 + 3,02,083.33)      = ₹9,77,742 (0.9727 × ₹10,05,208)
LOG4SHELL_EXPECTED = MAX_YEARLY_CHANCE * (1.25 * (125_000 + 4 * 500_000 + 1_250_000) / 6 + (0.1 + 1.6 + 1.2) / 6 * 1.25 * 500_000)
# Hand-checked: the phishing scenario default, v1: 0.6 × (50,000 + 4 × 2,00,000 + 10,00,000) / 6 = ₹1,85,000.
#   v2 (RISK-T3, at most once a year): (1 - e^-0.6) × ₹3,08,333.33 = ₹1,39,116 (0.4512 × ₹3,08,333)
#   R1-B: default λ 0.5 (payment tricks now counted as their own scenario): (1 - e^-0.5) × ₹3,08,333.33 = ₹1,21,320
PHISHING_EXPECTED = -math.expm1(-0.5) * (50_000 + 4 * 200_000 + 1_000_000) / 6

ONE_ASSET_ONLY = {f"{key}": {"lambda": 0.0} for key in ("phishing", "ransomware", "stolen_credentials", "misconfiguration", "supplier_breach",
                                                       "payment_fraud")}

REFERENCE_CASES = {
    "log4shell_portal": {
        "title": "One critical internet-facing asset with Log4Shell (KEV, EPSS 0.8)",
        "inputs": case_inputs([asset("portal", "critical", True, 125_000, 500_000, 1_250_000, {"CVE-2021-44228": "affected"})],
                              scenarios=ONE_ASSET_ONLY, cves={"CVE-2021-44228": {"epss": 0.8, "cvss": 10.0, "kev": True}}),
        "expected": LOG4SHELL_EXPECTED,
    },
    "phishing_only": {
        "title": "Phishing scenario only (default λ 0.5, ₹50,000 · ₹2,00,000 · ₹10,00,000)",
        "inputs": case_inputs([], scenarios={k: v for k, v in ONE_ASSET_ONLY.items() if k != "phishing"}),
        "expected": PHISHING_EXPECTED,
    },
    "small_company": {
        "title": "Small mixed company: 3 assets + all five scenarios with defaults (no exact answer; must settle)",
        "inputs": case_inputs([
            asset("web", "high", True, 1_00_000, 4_00_000, 20_00_000, {"CVE-A": "affected"}),
            asset("erp", "critical", False, 2_00_000, 8_00_000, 40_00_000, {"CVE-B": "possibly_affected", "CVE-C": "hand-typed"}),
            asset("nas", "medium", False, 50_000, 1_50_000, 6_00_000, {"CVE-D": "affected"}),
        ], cves={"CVE-A": {"epss": 0.3, "cvss": 9.8, "kev": True}, "CVE-B": {"epss": 0.05, "cvss": 7.5, "kev": False},
                 "CVE-C": {"epss": 0.02, "cvss": None, "kev": False}, "CVE-D": {"epss": 0.6, "cvss": 6.5, "kev": False}}),
        "expected": None,
    },
}


def study(sizes=SIZES, seed=snapshot.DEFAULT_SEED, cases=None):
    """{case: [{"years", "ale", "ale_error"} for each size]} — the convergence curves."""
    rows = {}
    for key in cases or REFERENCE_CASES:
        rows[key] = [{"years": n, **{k: snapshot.run(REFERENCE_CASES[key]["inputs"], seed, n)["total"][k] for k in ("ale", "ale_error")}}
                     for n in sizes]
    return rows
