"""RISK-T1: the "₹6.9 crore for an internal wiki" figure, checked by hand (docs/evidence/RISK/RISK-T1-wiki-figure.md).

Verdict: the maths is right for its inputs. The size comes from (1) the loss range (₹2.43 crore most
likely per incident, migrated from the old database's US$2,60,000 × 93.35) and (2) the λ rule hitting
its ceiling (success chance capped at 95%, KEV ×2.5) because three of the 11 Confluence CVEs have EPSS ≈ 1.
These tests pin that reasoning so a future change to the maths shows up here.
"""
import math
from types import SimpleNamespace

from hypothesis import given, settings
from hypothesis import strategies as st

from app.risk.engine import SECONDARY_SHARE, pert_mean, quantify_risk, severity_scale
from app.risk.lambda_rule import (BASE_RATE, CALIBRATION, INTERNET_FACTOR, KEV_FACTOR, MAX_YEARLY_CHANCE, SUCCESS_MAX,
                                  asset_lambda)

# The 11 "affected" Confluence 8.4.1 CVEs on EIS-WIKI-01, as stored on 2026-12-02: (EPSS, in KEV, CVSS).
WIKI_CVES = {
    "CVE-2023-22512": (0.15053, False, 7.5), "CVE-2023-22515": (0.99995, True, 9.8),
    "CVE-2023-22518": (0.99999, True, 9.8), "CVE-2023-22522": (0.12947, False, 8.8),
    "CVE-2023-22527": (0.99999, True, 9.8), "CVE-2024-21677": (0.00926, False, 8.8),
    "CVE-2024-21678": (0.00471, False, 8.5), "CVE-2024-21683": (0.88267, False, 8.8),
    "CVE-2024-21686": (0.0089, False, 8.7), "CVE-2024-21690": (0.00748, False, 8.2),
    "CVE-2026-21589": (0.90952, True, 9.3),
}
WIKI_RANGE = (6_067_750.0, 24_271_000.0, 60_677_500.0)   # ₹ low / likely / high = US$65,000 / 2,60,000 / 6,50,000 × 93.35


def intel_of(cves):
    return {cve: SimpleNamespace(epss=e, kev=k, cvss=c) for cve, (e, k, c) in cves.items()}


def wiki(loss=WIKI_RANGE, cves=WIKI_CVES, tier="high", internet=False):
    findings = [SimpleNamespace(software_id=1, cve_id=cve, label="affected") for cve in cves]
    return SimpleNamespace(id="EIS-WIKI-01", criticality_tier=tier, internet_facing=internet, lambda_override=None,
                           lambda_override_reason=None, loss_low_inr=loss[0], loss_likely_inr=loss[1],
                           loss_high_inr=loss[2], software=[], findings=findings)


def test_wiki_lambda_by_hand():
    """v2: λ = 0.6 (high) × 1 (internal) × 2.5 (KEV) × 0.95 (success chance, at its ceiling) = 1.425 per year.
    v3 (deep test): × 0.02 calibration = 0.0285 per year (2.8% a year, below the 3% per-system cap)."""
    labels = {cve: "affected" for cve in WIKI_CVES}
    result = asset_lambda(wiki(), labels, intel_of(WIKI_CVES))
    assert math.isclose(result["vulnerability"], 0.95) and math.isclose(result["tef"], CALIBRATION * 1.5)
    assert math.isclose(result["lef"], CALIBRATION * 1.425)


def test_wiki_expected_loss_by_hand():
    """One incident costs (primary + secondary) × severity scale; ALE = λ × that.

    scale = 0.75 + 9.8 / 20 = 1.24
    primary   = PERT mean(60,67,750 / 2,42,71,000 / 6,06,77,500) = 2,73,04,875
    secondary = 2,42,71,000 × PERT mean(0.1 / 0.4 / 1.2) = 2,42,71,000 × 0.48333… = 1,17,30,983
    one incident = (2,73,04,875 + 1,17,30,983) × 1.24 = ₹4,84,04,464
    v1 (Poisson): ALE = 1.425 × 4,84,04,464 = ₹6,89,76,362 (about ₹6.9 crore).
    v2 (RISK-T2, at most one break-in a year): ALE = (1 - e^-1.425) × 4,84,04,464 = 0.7595 × … = ₹3,67,62,781 (≈ ₹3.7 crore),
    give or take the simulation's ± error.
    """
    scale = severity_scale([c for _, _, c in WIKI_CVES.values()])
    assert math.isclose(scale, 1.24)
    primary = pert_mean(*WIKI_RANGE)
    secondary = WIKI_RANGE[1] * pert_mean(*SECONDARY_SHARE)
    assert math.isclose(primary, 27_304_875) and math.isclose(secondary, 11_730_983.33, rel_tol=1e-9)
    by_hand = 1.425 * (primary + secondary) * scale
    assert math.isclose(by_hand, 68_976_362, rel_tol=1e-6)   # the old v1 figure, kept as the record of RISK-T1
    by_hand = (1 - math.exp(-1.425)) * (primary + secondary) * scale
    assert math.isclose(by_hand, 36_762_781, rel_tol=1e-6)
    by_hand = (1 - math.exp(-CALIBRATION * 1.425)) * (primary + secondary) * scale   # v3: about ₹13.6 lakh
    result = quantify_risk(wiki(), intel_of(WIKI_CVES))
    assert abs(result["ale"] - by_hand) < 3 * result["ale_error"]


def test_the_same_wiki_with_the_repo_seed_range_is_100_times_smaller():
    """assets.json (the fresh-install seed) has ₹60,677.5 / 2,42,710 / 6,06,775 for this wiki: 1/100 of the
    live range. The simulation is linear in the loss range, so the ALE is exactly 1/100 too (≈ ₹6.9 lakh)."""
    big = quantify_risk(wiki(), intel_of(WIKI_CVES))["ale"]
    small = quantify_risk(wiki(tuple(v / 100 for v in WIKI_RANGE)), intel_of(WIKI_CVES))["ale"]
    assert math.isclose(small * 100, big, rel_tol=1e-6)


cve_sets = st.dictionaries(st.from_regex(r"CVE-20\d\d-\d{4,5}", fullmatch=True),
                           st.tuples(st.floats(0, 1), st.booleans(), st.floats(0, 10)), max_size=40)


@settings(max_examples=60, deadline=None)
@given(cves=cve_sets, tier=st.sampled_from(sorted(BASE_RATE)), internet=st.booleans())
def test_lambda_never_passes_its_ceiling_however_many_cves(cves, tier, internet):
    """Many CVEs on one product can't push λ without limit: at most base × internet × KEV × 95%."""
    result = asset_lambda(wiki(cves=cves, tier=tier, internet=internet), {c: "affected" for c in cves}, intel_of(cves))
    ceiling = CALIBRATION * BASE_RATE[tier] * (INTERNET_FACTOR if internet else 1.0) * KEV_FACTOR * SUCCESS_MAX
    assert 0 <= result["lef"] <= ceiling + 1e-12 and result["probability"] <= MAX_YEARLY_CHANCE


@settings(max_examples=25, deadline=None)
@given(factor=st.floats(0.001, 1000))
def test_ale_scales_exactly_with_the_loss_range(factor):
    """Same CVEs, loss range × k → ALE × k: the money figure is only as big as the range typed in."""
    base = quantify_risk(wiki(), intel_of(WIKI_CVES))["ale"]
    scaled = quantify_risk(wiki(tuple(v * factor for v in WIKI_RANGE)), intel_of(WIKI_CVES))["ale"]
    assert math.isclose(scaled, base * factor, rel_tol=1e-6, abs_tol=0.02)   # results are rounded to the paisa
