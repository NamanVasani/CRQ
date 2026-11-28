"""S3-T7: Linux distribution packages (backports) are "possibly affected" unless a distro advisory decides.

Recorded real answers: NVD CVE-2022-0778 (OpenSSL) and OSV UBUNTU-CVE-2022-0778 (no internet).
"""
import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.intel.adapters as adapters
import app.services.assessment as assessment
import app.services.refresh as refresh
from app.db.models import Asset, Finding
from app.intel.distro import compare_deb, distro_of, osv_ecosystem, upstream
from app.intel.ranges import load_nvd, load_osv
from app.inventory.store import get_or_create_software, tag_links

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
CVE = "CVE-2022-0778"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def add_server(engine, openssl_version, os_row=("Canonical", "Ubuntu", "20.04"), asset_id="LNX-1"):
    with Session(engine) as db:
        asset = Asset(org_id=1, id=asset_id, name=f"Linux server {asset_id}", asset_type="server", criticality_tier="high",
                      internet_facing=True, source="manual")
        rows = [("OpenSSL", "OpenSSL", openssl_version)] + ([os_row] if os_row else [])
        asset.software = [get_or_create_software(db, vendor, product, version) for vendor, product, version in rows]
        db.add(asset)
        db.flush()
        tag_links(db, asset_id, "manual")
        db.commit()


def label(engine, asset_id="LNX-1"):
    with Session(engine) as db:
        assessment.recalculate_risk(db)
        finding = db.scalars(select(Finding).where(Finding.asset_id == asset_id, Finding.cve_id == CVE,
                                                   Finding.product == "cpe:2.3:a:openssl:openssl")).one()
        return finding.label, finding.reason, finding.source


@pytest.fixture
def openssl_ranges(stored_db):
    with Session(stored_db) as db:
        load_nvd(db, fixture("nvd_openssl.json"))
        db.commit()
    return stored_db


def load_ubuntu_advisory(engine):
    with Session(engine) as db:
        load_osv(db, fixture("osv_ubuntu_openssl.json"))
        db.commit()


def test_backport_fixture_is_labelled_possibly(openssl_ranges):
    """Ubuntu's openssl 1.1.1f-1ubuntu2.12: upstream 1.1.1f is inside the NVD range, but Ubuntu
    may have backported the fix. With no advisory loaded: possibly_affected, never affected."""
    add_server(openssl_ranges, "1.1.1f-1ubuntu2.12")
    result, reason, _ = label(openssl_ranges)
    assert result == "possibly_affected"
    assert "Ubuntu package built from 1.1.1f" in reason and "backported" in reason


def test_backport_ubuntu_advisory_confirms_fixed(openssl_ranges):
    load_ubuntu_advisory(openssl_ranges)
    add_server(openssl_ranges, "1.1.1f-1ubuntu2.12")
    result, reason, source = label(openssl_ranges)
    assert result == "not_affected" and "backport" in reason and "1.1.1f-1ubuntu2.12" in reason
    assert source == "NVD + UBUNTU-CVE-2022-0778 (OSV)"


def test_backport_ubuntu_advisory_confirms_affected(openssl_ranges):
    load_ubuntu_advisory(openssl_ranges)
    add_server(openssl_ranges, "1.1.1f-1ubuntu2.11")
    result, reason, _ = label(openssl_ranges)
    assert result == "affected" and "older than the fixed package 1.1.1f-1ubuntu2.12" in reason


def test_backport_advisory_for_another_release_is_not_used(openssl_ranges):
    """An Ubuntu 18.04 server can't use the 20.04 advisory: stays possibly."""
    load_ubuntu_advisory(openssl_ranges)
    add_server(openssl_ranges, "1.1.1f-1ubuntu2.12", os_row=("Canonical", "Ubuntu", "18.04"))
    assert label(openssl_ranges)[0] == "possibly_affected"


def test_backport_without_os_row_and_red_hat_stay_possibly(openssl_ranges):
    load_ubuntu_advisory(openssl_ranges)
    add_server(openssl_ranges, "1.1.1f-1ubuntu2.12", os_row=None, asset_id="LNX-2")
    assert label(openssl_ranges, "LNX-2")[0] == "possibly_affected"
    add_server(openssl_ranges, "1.1.1k-7.el8_6", os_row=("Red Hat", "Red Hat Enterprise Linux", "8"), asset_id="LNX-3")
    result, reason, _ = label(openssl_ranges, "LNX-3")
    assert result == "possibly_affected" and "Red Hat package" in reason


def test_backport_upstream_outside_range_is_not_affected(openssl_ranges):
    add_server(openssl_ranges, "1:1.1.1n-0+deb11u5", os_row=("Debian", "Debian", "11"))
    result, reason, _ = label(openssl_ranges)
    assert result == "not_affected" and "upstream version 1.1.1n" in reason


def test_backport_plain_upstream_version_is_still_affected(openssl_ranges):
    """A self-built OpenSSL 1.1.1f (no distro part) has no backports: affected."""
    add_server(openssl_ranges, "1.1.1f")
    assert label(openssl_ranges)[0] == "affected"


@pytest.mark.parametrize("version, distro, base", [
    ("1.1.1f-1ubuntu2.12", "ubuntu", "1.1.1f"), ("1:1.1.1n-0+deb11u5", "debian", "1.1.1n"),
    ("1.1.1k-7.el8_6", "red hat", "1.1.1k"), ("3.0.2-0ubuntu1.10", "ubuntu", "3.0.2"),
    ("2.14.1", None, "2.14.1"), ("1.24.0", None, "1.24.0")])
def test_backport_distro_versions_are_recognised(version, distro, base):
    assert distro_of(version) == distro
    assert upstream(version) == base


@pytest.mark.parametrize("smaller, bigger", [
    ("1.1.1f-1ubuntu2.9", "1.1.1f-1ubuntu2.12"), ("1.1.1f-1ubuntu2.11", "1.1.1f-1ubuntu2.12"),
    ("2.0", "1:1.0"), ("1.0~rc1", "1.0"), ("1.1.1-1ubuntu2.1~18.04.14", "1.1.1-1ubuntu2.1~18.04.15"),
    ("1.0.2g-1ubuntu4.fips.4.20.1", "1.0.2g-1ubuntu4.fips.4.20.2")])
def test_backport_package_versions_compare_like_dpkg(smaller, bigger):
    assert compare_deb(smaller, bigger) == -1 and compare_deb(bigger, smaller) == 1
    assert compare_deb(bigger, bigger) == 0


def test_backport_osv_ecosystem_names():
    assert osv_ecosystem("canonical-ubuntu", "20.04") == "Ubuntu:20.04:LTS"
    assert osv_ecosystem("canonical-ubuntu", "23.10") == "Ubuntu:23.10"
    assert osv_ecosystem("debian-debian", "11") == "Debian:11"
    assert osv_ecosystem("canonical-ubuntu", "") is None and osv_ecosystem("red-hat-red-hat-enterprise-linux", "8") is None


def test_backport_refresh_downloads_the_right_advisory(openssl_ranges, monkeypatch):
    asked = []
    def fake_query(ecosystem, package, version=None):
        asked.append((ecosystem, package))
        return adapters.FeedResult({"vulns": [fixture("osv_ubuntu_openssl.json")]}, "osv", "2026-11-27T00:00:00+00:00", None)
    monkeypatch.setattr(adapters, "osv_query", fake_query)
    add_server(openssl_ranges, "1.1.1f-1ubuntu2.12")
    assert refresh.step_advisories() == []
    assert asked == [("Ubuntu:20.04:LTS", "openssl")]
    assert label(openssl_ranges)[0] == "not_affected"


def test_backport_unknown_version_stays_unknown(openssl_ranges):
    load_ubuntu_advisory(openssl_ranges)
    add_server(openssl_ranges, None)
    assert label(openssl_ranges)[0] == "unknown"
