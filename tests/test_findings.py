"""S3-T6: findings join asset -> software -> CVE -> label, each with its evidence, and drive the risk.

Ranges come from the recorded real NVD answer for Log4Shell (no internet).
"""
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.api.findings as findings_api
import app.services.assessment as assessment
from app.db.models import Asset, Finding, asset_cves
from app.intel.ranges import load_nvd, mark_complete
from app.inventory.quality import inventory_quality
from app.inventory.software_rows import add_rows, edit_row
from tests.fake_request import OWNER

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
LOG4SHELL = "CVE-2021-44228"


def load_log4shell(engine):
    with Session(engine) as db:
        load_nvd(db, json.loads((FIXTURES / "nvd_log4shell.json").read_text()))
        mark_complete(db, "cpe:2.3:a:apache:log4j")   # Log4j's own list is there; the other products named in it stay unchecked
        db.commit()
        assessment.recalculate_risk(db)


def finding_for(engine, asset_id, version=None):
    with Session(engine) as db:
        rows = db.scalars(select(Finding).where(Finding.asset_id == asset_id, Finding.cve_id == LOG4SHELL)).all()
        return [r for r in rows if version is None or r.version == version]


def test_findings_log4j_on_the_portal_is_affected_with_evidence(stored_db):
    load_log4shell(stored_db)
    [finding] = finding_for(stored_db, "EIS-WEB-01")
    assert finding.label == "affected" and finding.version == "2.14.1"
    view = findings_api.finding(OWNER, finding.id)
    evidence = view["evidence"]
    assert view["asset_name"] == "Logistics Customer Portal" and view["software"] == "Apache Log4j"
    assert "2.14.1 is inside from 2.13.0 (including) up to 2.15.0 (excluding)" == evidence["reason"]
    assert evidence["product"] == "cpe:2.3:a:apache:log4j" and evidence["source"] == "NVD"
    assert "recognised as Apache Log4j" in evidence["name_match"]
    assert "exactly 2.0-beta9" in evidence["ranges"] and evidence["data_date"].startswith("2026-")
    assert findings_api.finding(OWNER, 999999).status_code == 404


def test_findings_drive_the_risk_and_a_fixed_version_drops_out(stored_db):
    load_log4shell(stored_db)
    with Session(stored_db) as db:
        assert asset_cves(db.get(Asset, "EIS-WEB-01")) == [LOG4SHELL]
        software_id = next(s.id for s in db.get(Asset, "EIS-WEB-01").software if s.product == "Apache Log4j")
        row, errors, _ = edit_row(db, 1, "EIS-WEB-01", software_id, {"vendor": "", "product": "Apache Log4j", "version": "2.17.1"})
        assert not errors
        assessment.recalculate_risk(db)
    [finding] = finding_for(stored_db, "EIS-WEB-01")
    assert finding.label == "not_affected" and "outside" in finding.reason
    with Session(stored_db) as db:
        assert asset_cves(db.get(Asset, "EIS-WEB-01")) == []   # checked and fixed: no longer counted


def test_findings_unknown_version_is_unknown_never_safe(stored_db):
    load_log4shell(stored_db)
    with Session(stored_db) as db:
        ok, errors, _, _ = add_rows(db, 1, [{"asset_id": "EIS-DB-01", "vendor": "", "product": "log4j-core", "version_unknown": True}])
        assert ok, errors
        assessment.recalculate_risk(db)
        [finding] = finding_for(stored_db, "EIS-DB-01")
        assert finding.label == "unknown" and "not the same as safe" in finding.reason
        assert LOG4SHELL not in asset_cves(db.get(Asset, "EIS-DB-01"))   # listed as "not assessed", not as risk
        assert inventory_quality(db, 1)["unconfirmed_matches"] >= 1


def test_findings_self_reported_rough_version_is_possibly(stored_db):
    load_log4shell(stored_db)
    with Session(stored_db) as db:
        db.get(Asset, "EIS-DB-01").source = "self-reported"
        db.commit()
        from app.inventory.software_rows import _link
        _link(db, {"asset_id": "EIS-DB-01", "vendor": "", "product": "Apache Log4j", "version": "2.14.1",
                   "version_status": "known"}, "self-reported")
        db.commit()
        assessment.recalculate_risk(db)
    [finding] = finding_for(stored_db, "EIS-DB-01")
    assert finding.label == "possibly_affected"


def test_findings_api_lists_worst_first_and_hides_not_affected(stored_db):
    load_log4shell(stored_db)
    result = findings_api.findings(OWNER)
    assert result["counts"]["affected"] == 1
    assert [f["label"] for f in result["findings"]] == ["affected"]
    assert findings_api.findings(OWNER, include_not_affected=True)["findings"][0]["label"] == "affected"
    status = {row["software"]: row["status"] for row in result["software"]}
    assert status["Apache Log4j"] == "checked"
    assert status["Amazon S3"].startswith("cloud service")
    assert status["Salesforce"].startswith("cloud service")
    assert status["NGINX"].startswith("no affected-version data")
    assert status["Microsoft Windows 11"].startswith("no NVD name")


def test_findings_without_ranges_keep_the_hand_typed_cves(stored_db):
    """Until a product's ranges are downloaded, its hand-typed CVEs still drive the risk (no silent drop)."""
    with Session(stored_db) as db:
        assert asset_cves(db.get(Asset, "EIS-MFT-01")) == ["CVE-2023-34362"]
        assert db.scalar(select(Finding.id).limit(1)) is None
    assert findings_api.findings(OWNER)["counts"] == {"affected": 0, "possibly_affected": 0, "unknown": 0, "unconfirmed": 0, "not_affected": 0}


def test_findings_quality_panel_counts_software_not_checked(stored_db):
    load_log4shell(stored_db)
    with Session(stored_db) as db:
        quality = inventory_quality(db, 1)
    assert quality["unconfirmed_matches"] == 0
    assert quality["software_not_checked"] == 11   # every demo product except Log4j
