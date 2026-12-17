"""S1-T8: CVSS scores are read by version, and a missing score is unknown (None), never 0 (bug R04).

NVD answers are sample files in tests/fixtures/nvd (no internet).
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

import app.intel.feeds as feeds
import app.services.assessment as assessment
from app.db.models import CVEIntel
from app.risk.engine import quantify_risk

NVD_SAMPLES = Path(__file__).parent / "fixtures" / "nvd"


def nvd_answer(monkeypatch, sample):
    data = json.loads((NVD_SAMPLES / sample).read_text())
    monkeypatch.setattr(feeds, "http_json", lambda url, params=None: data)


@pytest.mark.parametrize("sample, expected", [
    ("v40_only.json", (9.3, "4.0")),                   # R04: only a v4.0 score; was read as 0
    ("v31_primary_and_secondary.json", (6.5, "3.1")),  # newest version; NVD's own (Primary) score first
    ("v2_only.json", (7.5, "2.0")),
    ("no_score.json", (None, None)),                   # no score yet: unknown, not 0
    ("not_found.json", (None, None)),
])
def test_cvss_is_read_by_version(monkeypatch, sample, expected):
    nvd_answer(monkeypatch, sample)
    assert feeds.fetch_cvss("CVE-TEST") == expected


def test_cvss_unknown_score_is_stored_as_null_with_its_version(stored_db, monkeypatch):
    scores = {"CVE-2021-44228": (9.3, "4.0"), "CVE-2023-34362": (None, None)}
    monkeypatch.setattr(assessment, "collect_live_intel", lambda ids, known=(): (
        {cve: 0.2 for cve in ids}, {}, {cve: scores.get(cve, (7.5, "3.1")) for cve in ids}, {}))
    assert assessment.refresh_risk() == []
    with Session(stored_db) as db:
        log4j, moveit = db.get(CVEIntel, "CVE-2021-44228"), db.get(CVEIntel, "CVE-2023-34362")
        assert (log4j.cvss, log4j.cvss_version) == (9.3, "4.0")
        assert (moveit.cvss, moveit.cvss_version) == (None, None)
    shown = {cve["cve_id"]: cve for asset in assessment.dashboard_payload(1)["assets"] for cve in asset["cves"]}
    assert (shown["CVE-2023-34362"]["cvss"], shown["CVE-2023-34362"]["cvss_version"]) == (None, None)
    assert (shown["CVE-2021-44228"]["cvss"], shown["CVE-2021-44228"]["cvss_version"]) == (9.3, "4.0")


def test_cvss_failed_download_keeps_the_previous_score(stored_db, monkeypatch):
    with Session(stored_db) as db:
        before = db.get(CVEIntel, "CVE-2021-44228")
        previous = (before.cvss, before.cvss_version)
    # NVD failed for every CVE: no scores came back, only errors.
    monkeypatch.setattr(assessment, "collect_live_intel", lambda ids, known=(): (
        {cve: 0.2 for cve in ids}, {}, {}, {"nvd": [f"NVD {cve}: timed out" for cve in ids]}))
    assessment.refresh_risk()
    with Session(stored_db) as db:
        after = db.get(CVEIntel, "CVE-2021-44228")
        assert (after.cvss, after.cvss_version) == previous


def test_cvss_unknown_score_uses_the_neutral_default_in_the_maths():
    asset = SimpleNamespace(
        id="A", criticality_tier="high", internet_facing=True,
        loss_low_inr=25_000.0, loss_likely_inr=100_000.0, loss_high_inr=250_000.0,
        software=[SimpleNamespace(cve_list=["CVE-1"])],
    )
    unknown = quantify_risk(asset, {"CVE-1": SimpleNamespace(epss=0.3, cvss=None, kev=False)})
    neutral = quantify_risk(asset, {"CVE-1": SimpleNamespace(epss=0.3, cvss=5.0, kev=False)})
    assert unknown["ale"] > 0
    assert unknown["curve"][-1]["loss_inr"] == pytest.approx(neutral["curve"][-1]["loss_inr"], rel=0.25)
