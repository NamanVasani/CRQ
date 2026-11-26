"""S3-T3: affected version ranges are loaded from NVD and OSV into vuln_ranges.

Recorded real answers (tests/fixtures/feeds), no internet.
"""
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.intel.adapters as adapters
import app.services.refresh as refresh
from app.db.models import VulnRange
from app.intel.ranges import describe, load_nvd, load_osv, parse_nvd

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
LOG4J = "cpe:2.3:a:apache:log4j"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def log4j_rows(db, source="nvd"):
    rows = db.scalars(select(VulnRange).where(VulnRange.cve_id == "CVE-2021-44228", VulnRange.source == source)).all()
    return rows


def test_ranges_log4shell_from_nvd_has_the_correct_ranges(stored_db):
    with Session(stored_db) as db:
        assert load_nvd(db, fixture("nvd_log4shell.json")) == 1
        db.commit()
        rows = [r for r in log4j_rows(db) if r.product == LOG4J]
        ranges = sorted((r.version_start, r.start_including, r.version_end, r.end_including) for r in rows if not r.version_exact)
        assert ranges == [("2.0.1", True, "2.3.1", False), ("2.13.0", True, "2.15.0", False), ("2.4.0", True, "2.12.2", False)]
        assert sorted(r.version_exact for r in rows if r.version_exact) == ["2.0", "2.0-beta9", "2.0-rc1", "2.0-rc2"]
        assert all(r.condition is None and not r.all_versions for r in rows)
        assert all(r.data_date.startswith("2026-") and r.record_id == "CVE-2021-44228" for r in rows)
        text = sorted(describe(r) for r in rows)
        assert "from 2.13.0 (including) up to 2.15.0 (excluding)" in text
        assert "exactly version 2.0-beta9" in text


def test_ranges_and_configurations_get_a_condition(stored_db):
    """Products only affected together with another product (NVD AND rules) are marked."""
    with Session(stored_db) as db:
        load_nvd(db, fixture("nvd_log4shell.json"))
        conditional = [r for r in log4j_rows(db) if r.condition]
        assert conditional and all(r.condition.startswith("only") for r in conditional)
        assert not any(r.product == LOG4J for r in conditional)


def test_ranges_loading_twice_does_not_duplicate(stored_db):
    with Session(stored_db) as db:
        load_nvd(db, fixture("nvd_log4shell.json"))
        first = len(log4j_rows(db))
        load_nvd(db, fixture("nvd_log4shell.json"))
        assert len(log4j_rows(db)) == first


def test_ranges_osv_log4shell_ranges(stored_db):
    with Session(stored_db) as db:
        load_osv(db, fixture("osv_log4shell.json"))
        rows = [r for r in log4j_rows(db, "osv") if r.product == "osv:Maven:org.apache.logging.log4j:log4j-core"]
        assert sorted((r.version_start, r.version_end, r.end_including) for r in rows) == [
            ("2.0-beta9", "2.3.1", False), ("2.13.0", "2.15.0", False), ("2.4", "2.12.2", False)]
        last = [r for r in log4j_rows(db, "osv") if r.product == "osv:Maven:com.guicedee.services:log4j-core"]
        assert [(r.version_start, r.version_end, r.end_including) for r in last] == [(None, "1.2.1.2-jre17", True)]


def test_ranges_osv_distro_advisory(stored_db):
    with Session(stored_db) as db:
        load_osv(db, fixture("osv_ubuntu_openssl.json"))
        rows = db.scalars(select(VulnRange).where(VulnRange.product == "osv:Ubuntu:20.04:LTS:openssl")).all()
        assert [(r.cve_id, r.version_start, r.version_end) for r in rows] == [("CVE-2022-0778", None, "1.1.1f-1ubuntu2.12")]


def test_ranges_all_versions_and_no_version_rules():
    cve = {"configurations": [{"nodes": [{"operator": "OR", "cpeMatch": [
        {"vulnerable": True, "criteria": "cpe:2.3:a:acme:tool:*:*:*:*:*:*:*:*"},
        {"vulnerable": True, "criteria": "cpe:2.3:a:acme:other:-:*:*:*:*:*:*:*"},
        {"vulnerable": False, "criteria": "cpe:2.3:o:acme:os:1:*:*:*:*:*:*:*"},
        {"vulnerable": True, "criteria": "cpe:2.3:a:acme:tool:*:*:*:*:*:*:*:*", "versionEndIncluding": "3.1"}]}]}]}
    rows = parse_nvd(cve)
    assert [(r["product"], r["all_versions"], r["version_end"], r["end_including"]) for r in rows] == [
        ("cpe:2.3:a:acme:tool", True, None, False), ("cpe:2.3:a:acme:tool", False, "3.1", True)]


def test_ranges_refresh_step_loads_inventory_products(stored_db, monkeypatch):
    asked = []
    def fake_product(cpe):
        asked.append(cpe)
        return adapters.FeedResult(fixture("nvd_log4shell.json"), "nvd", "2026-11-27T00:00:00+00:00", "2026-08-11")
    monkeypatch.setattr(adapters, "nvd_product", fake_product)
    assert refresh.step_ranges() == []
    assert "cpe:2.3:a:apache:log4j" in asked and "cpe:2.3:a:postgresql:postgresql" in asked
    # S3-T5: products outside the catalogue are found by the name matcher too
    assert {"cpe:2.3:a:progress:moveit_transfer", "cpe:2.3:a:citrix:netscaler_application_delivery_controller"} <= set(asked)
    with Session(stored_db) as db:
        assert any(r.product == LOG4J for r in log4j_rows(db))


def test_ranges_refresh_step_reports_offline_without_cache(stored_db):
    errors = refresh.step_ranges()
    assert errors and all("no saved copy" in e for e in errors)
