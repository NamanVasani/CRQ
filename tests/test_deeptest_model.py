"""Deep test (Dec 2026): the λ rule v3 gives believable yearly figures for a small firm.

Before v3, a 50-system firm with old web servers had several full break-ins a year (each critical internet-facing
system 98.6% a year) and about ₹1.3 crore a year expected loss with no turnover. v3 counts only the top 3 weaknesses,
caps one system at 3% a year, calibrates to Cyentia IRIS 2025 (about 9% of firms a year) and counts DoS-only flaws as
downtime. These tests rebuild the 50 systems of tests/fixtures/owner_upload_50.csv with pessimistic threat data.
"""
import csv
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from app.customer import business, profile
from app.risk import snapshot
from app.risk.lambda_rule import (DOS_LOSS_SHARE, KEV_FACTOR, MAX_YEARLY_CHANCE, UNKNOWN_VERSION_CHANCE, asset_lambda,
                                  version_needed)

OWNER_FILE = Path(__file__).parent / "fixtures" / "owner_upload_50.csv"
SIZE = {"critical": "large", "high": "medium", "medium": "small", "low": "small"}
NO_SCENARIOS = {key: {"lambda": 0.0} for key in ("phishing", "ransomware", "stolen_credentials", "misconfiguration",
                                                 "supplier_breach", "payment_fraud")}


def firm(band=None):
    """The 50 systems, each server with 12 known weaknesses (top EPSS 0.2 / 0.15 / 0.1 …, like old Apache / Nginx), one
    actively attacked (KEV, EPSS 0.97) in every 10 systems, and the HTTP/2 Rapid Reset DoS (KEV, EPSS 0.99999) on every
    Nginx: a little worse than the real file with live data (0.17 break-ins a year)."""
    rows = list(csv.DictReader(OWNER_FILE.open(encoding="utf-8")))
    assets, intel = [], {}
    for number, row in enumerate(rows):
        tier = row["criticality"].strip().lower()
        loss = business.check_loss(SIZE[tier], [], band)
        cves = {}
        top = 0.97 if number % 10 == 0 else 0.2
        for k, epss in enumerate((top, 0.15, 0.1, 0.1, 0.05, 0.05, 0.02, 0.01, 0.01, 0.01, 0.01, 0.01)):
            cve = f"CVE-2025-{number:02d}{k:02d}"
            cves[cve] = "affected"
            intel[cve] = {"epss": epss, "cvss": 9.8 if k == 0 else 7.5, "kev": k == 0 and number % 10 == 0}
        if "nginx" in row["Server"].lower():
            cves["CVE-2023-44487"] = "affected"
        assets.append({"id": f"A{number:02d}", "name": row["asset_name"], "criticality_tier": tier,
                       "internet_facing": row["internet_facing"].strip().lower() == "yes", **loss,
                       "lambda_override": None, "lambda_override_reason": None, "cves": cves})
    intel["CVE-2023-44487"] = {"epss": 0.99999, "cvss": 7.5, "kev": True, "dos_only": True}
    return {"assets": assets, "intel": intel, "scenarios": NO_SCENARIOS, "controls": {},
            "profile": {"turnover_band": band} if band else {}}


def yearly(inputs):
    losses, lambdas, _, together = snapshot.simulate(inputs)
    probabilities = [lambdas[a["id"]]["breach_probability"] for a in inputs["assets"]]   # break-ins (not downtime)
    any_hit = np.mean(np.sum([together[a["id"]] > 0 for a in inputs["assets"]], axis=0) > 0)
    return probabilities, float(any_hit), snapshot.run(inputs)["total"]["ale"]


def test_fifty_system_small_firm_has_a_believable_yearly_breach_rate():
    probabilities, any_hit, ale = yearly(firm())
    assert len(probabilities) == 50 and max(probabilities) <= MAX_YEARLY_CHANCE + 1e-12
    assert 0.05 <= sum(probabilities) <= 0.6        # was about 6 break-ins a year with v2
    assert 0.05 <= any_hit <= 0.55                   # any hit incl. downtime; IRIS 2025: about 9% of firms a year (typical)
    assert ale < 10_00_000                           # lakhs, not crores (v2: about ₹1.3 crore)


def test_small_turnover_gives_figures_in_lakhs_not_crores():
    for band in ("under_40l", "40l_1_5cr", "1_5cr_5cr"):
        _, _, ale = yearly(firm(band))
        assert 10_000 < ale < 10_00_000, (band, ale)
    small = yearly(firm("under_40l"))[2]
    assert small < yearly(firm("1_5cr_5cr"))[2] and small < 3_00_000


def test_no_turnover_still_uses_a_safe_default_cap():
    assert profile.loss_cap(None) == profile.DEFAULT_TURNOVER_INR * profile.LOSS_CAP_SHARE
    assert profile.loss_cap({"turnover_band": None, "turnover_inr": None}) == profile.loss_cap(None)


def _asset(**extra):
    return SimpleNamespace(id="X", criticality_tier="critical", internet_facing=True, lambda_override=None,
                           lambda_override_reason=None, software=[], **extra)


def test_only_the_top_three_weaknesses_count():
    many = {f"CVE-2020-{i:04d}": SimpleNamespace(epss=0.3, kev=False, cvss=7.0) for i in range(100)}
    three = dict(list(many.items())[:3])
    big = asset_lambda(_asset(), dict.fromkeys(many, "affected"), many)
    small = asset_lambda(_asset(), dict.fromkeys(three, "affected"), three)
    assert math.isclose(big["vulnerability"], small["vulnerability"]) and math.isclose(big["vulnerability"], 1 - 0.7 ** 3)


def test_dos_only_flaw_is_downtime_not_a_break_in():
    rapid = {"CVE-2023-44487": SimpleNamespace(epss=0.99999, kev=True, cvss=7.5, dos_only=True)}
    result = asset_lambda(_asset(), {"CVE-2023-44487": "affected"}, rapid)
    assert DOS_LOSS_SHARE <= result["impact"] < 0.25 and result["dos_only"] == ["CVE-2023-44487"]
    assert not any(step["value"] == KEV_FACTOR for step in result["steps"])   # not "actively attacked" as a break-in
    assert "denial-of-service" in result["text"]
    same_as_breach = asset_lambda(_asset(), {"CVE-2023-44487": "affected"},
                                  {"CVE-2023-44487": SimpleNamespace(epss=0.99999, kev=True, cvss=7.5)})
    assert same_as_breach["impact"] == 1.0


def test_unknown_version_of_a_commonly_attacked_app_is_not_safe():
    wordpress = _asset()
    wordpress.software = [SimpleNamespace(product="WordPress", version=None)]
    assert version_needed(wordpress) == ["WordPress"]
    result = asset_lambda(wordpress, {}, {})
    assert result["vulnerability"] == UNKNOWN_VERSION_CHANCE and result["probability"] > 0.005
    plain = _asset()
    plain.software = [SimpleNamespace(product="Tally Prime", version=None)]
    assert asset_lambda(plain, {}, {})["vulnerability"] == 0.01
    internal = SimpleNamespace(**{**vars(wordpress), "internet_facing": False})
    assert version_needed(internal) == []


def test_dos_vector_detection():
    from app.intel import impact
    assert impact.dos_only_from_vector("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H") is True
    assert impact.dos_only_from_vector("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H") is False
    assert impact.dos_only_from_vector("CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:N/VI:N/VA:H/SC:N/SI:N/SA:N") is True
    assert impact.dos_only_from_vector("AV:N/AC:L/Au:N/C:N/I:N/A:P") is True
    assert impact.dos_only_from_vector(None) is None
    answer = {"vulnerabilities": [{"cve": {"metrics": {"cvssMetricV31": [
        {"type": "Primary", "cvssData": {"vectorString": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H", "baseScore": 7.5}}]}}}]}
    assert impact.dos_only_from_nvd(answer) is True
    assert impact.dos_only("CVE-2023-44487") is True and impact.dos_only("CVE-2021-44228") is False
