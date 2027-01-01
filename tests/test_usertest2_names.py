"""Second user test, Jan 2027: every NVD name of a product is read (1), Java updates are compared (2), an Exchange build shows
no less danger than its year (8), and support end dates (9). The CVE rules below are NVD's own (2 Jan 2027).

Cases: an office with a Sophos firewall on old and on new firmware · a Tally PC with Java 8u202, written in every way people
write it · Java 8 without an update number · an Exchange server given as "2016" or as the build Exchange shows · SQL Server 2014 as a
year or a build · a NAS on DSM 6.2 · PostgreSQL 13 never sent on to a version that has ended itself · a fully updated program must
not become "attacked" because of an old name."""
import json
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import models
from app.db.models import Asset, Software
from app.intel import editions, eol, names, software_status
from app.intel.findings import ProductData, build_findings
from app.intel.names import match
from app.intel.ranges import load_product


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(software_status, "attacked_cves", lambda db: {"CVE-2022-3236"})
    monkeypatch.setattr(software_status, "kev_ids", lambda: {"CVE-2022-3236"})
    engine = create_engine("sqlite://")
    models.Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def cve(number, *rules):
    """rules: (NVD name, version, {NVD range fields})."""
    return {"cve": {"id": number, "lastModified": "2027-01-01", "configurations": [{"nodes": [{"operator": "OR", "cpeMatch": [
        {"vulnerable": True, "criteria": f"cpe:2.3:{name}:{version}:*:*:*:*:*:*" + (":*" if ":" not in version else ""), **extra}
        for name, version, extra in rules]}]}]}}


def load(db, vendor, product, version, *cves):
    """What a download of every name of the product brings: each name gets the entries that mention it."""
    for cpe in editions.cpes(match(vendor, product), product, version):
        load_product(db, cpe, {"vulnerabilities": [c for c in cves if any(m["criteria"].startswith(cpe + ":")
                                     for m in c["cve"]["configurations"][0]["nodes"][0]["cpeMatch"])]})
    db.commit()


def status(db, vendor, product, version):
    software = Software(vendor=vendor, product=product, version=version)
    asset = Asset(id="x", name="x", asset_type="firewall", criticality_tier="High", internet_facing=True, org_id=1, software=[software])
    db.add(asset)
    db.commit()
    build_findings(db)
    return software_status.asset_status(db, asset)["software"][0]


# ---- 1: names ------------------------------------------------------------------------------------

SOPHOS = [cve("CVE-2024-12727", ("o:sophos:firewall_firmware", "*", {"versionEndExcluding": "21.0.1"})),
          cve("CVE-2023-5552", ("a:sophos:firewall", "*", {"versionEndIncluding": "19.5.3"})),
          cve("CVE-2022-3236", ("a:sophos:firewall", "*", {"versionEndIncluding": "19.0.1"}))]


@pytest.mark.parametrize("version, problems, attacked", [("19.5.0", 2, 0), ("18.5.2", 3, 1), ("21.0.0", 1, 0)])
def test_1_sophos_firewall_problems_under_its_other_names_are_found(db, version, problems, attacked):
    load(db, "Sophos", "Sophos Firewall", version, *SOPHOS)
    row = status(db, "Sophos", "Sophos Firewall", version)
    assert (row["problems"], row["kev"]) == (problems, attacked)
    assert row["status"] not in ("checked_ok", "partly_checked")


def test_1_an_updated_sophos_firewall_has_no_false_alarm(db):
    load(db, "Sophos", "Sophos Firewall", "22.0.2", *SOPHOS)
    assert status(db, "Sophos", "Sophos Firewall", "22.0.2")["status"] == "checked_ok"


def test_1_a_product_is_not_checked_until_every_name_is_loaded(db):
    load_product(db, "cpe:2.3:o:sophos:sfos", {"vulnerabilities": []})
    db.commit()
    assert status(db, "Sophos", "Sophos Firewall", "22.0.2")["status"] in ("not_checked", "checking")


@pytest.mark.parametrize("vendor, product, version, name", [
    ("UltraVNC", "UltraVNC", "1.4.3", "a:uvnc:ultravnc"), ("osTicket", "osTicket", "1.17.2", "a:enhancesoft:osticket"),
    ("SuiteCRM", "SuiteCRM", "7.14.1", "a:suitecrm:suitecrm"), ("8x8", "Jitsi Meet", "2.0.9000", "a:8x8:jitsi_meet"),
    ("Microsoft", "Office", "2024", "a:microsoft:office_long_term_servicing_channel"), ("Microsoft", ".NET", "8.0.1", "a:microsoft:.net_core"),
    ("Microsoft", "Edge", "150.0.1", "a:microsoft:edge"), ("Apple", "macOS", "10.15.7", "o:apple:mac_os_x")])
def test_1_names_found_in_the_audit_are_asked(vendor, product, version, name):
    assert f"cpe:2.3:{name}" in editions.cpes(match(vendor, product), product, version)


@pytest.mark.parametrize("product, version, name", [
    ("macOS", "26.1", "mac_os_x"), ("Internet Information Services", "10.0", "internet_information_server"), ("OpenOffice", "4.1.17", "openoffice.org"),
    ("Oracle Database", "19.3", "database_11g"), ("Java", "17.0.9", "sun")])
def test_1_a_name_that_stood_for_old_versions_only_is_not_asked_about_new_ones(product, version, name):
    asked = editions.cpes(match("", product), product, version)
    assert asked and not any(name in cpe for cpe in asked)


def test_1_every_name_is_written_as_nvd_writes_it_and_belongs_to_a_known_product():
    data = json.loads(names.ALIASES_FILE.read_text())
    from app.inventory.catalogue import CATALOGUE_FILE
    known = {p["id"] for p in data["products"]} | {p["id"] for p in json.loads(CATALOGUE_FILE.read_text())["products"]}
    audit = (names.ALIASES_FILE.parents[2] / "docs" / "nvd_names_audit.md").read_text()
    for entry, cpes in data["more_cpes"].items():
        assert entry in known and len(cpes) == len(set(cpes))
        for cpe in cpes:
            assert cpe.startswith("cpe:2.3:") and cpe[8:].split(":")[0] in "aoh" and f"`{cpe[8:]}`" in audit, cpe
    for cpe in editions.ONLY_FOR:
        assert any(cpe in cpes for cpes in data["more_cpes"].values()), cpe


def test_1_the_old_edge_says_nothing_about_todays_edge(db):
    """Edge before 2020 was another program; its entries without an end must not make an updated Edge look attacked."""
    old = cve("CVE-2017-0037", ("a:microsoft:edge", "*", {}))
    new = cve("CVE-2026-96192", ("a:microsoft:edge", "*", {"versionEndExcluding": "155.0.4283.45"}))
    load(db, "Microsoft", "Edge", "156.0.5000.1", old, new)
    assert [c for c, (m, _, _) in ProductData(db, "Microsoft", "Edge", "156.0.5000.1").judge_all("known", None).items() if m.label != "not_affected"] == []
    labels = {c: m.label for c, (m, _, _) in ProductData(db, "Microsoft", "Edge", "44.18362").judge_all("known", None).items()}
    assert labels == {"CVE-2017-0037": "affected", "CVE-2026-96192": "affected"}


def test_1_an_old_names_endless_entry_uses_the_main_names_proof_of_age(db):
    """joomla:joomla stopped in 2009: that Joomla 6 is years newer can only be read from joomla:joomla!'s list."""
    endless = cve("CVE-2007-5065", ("a:joomla:joomla", "*", {}))
    fixed = cve("CVE-2023-23752", (r"a:joomla:joomla\!", "*", {"versionStartIncluding": "4.0.0", "versionEndExcluding": "4.2.8"}))
    dated = cve("CVE-2007-0387", ("a:joomla:joomla", "2007-01-18", {}))
    load(db, "Joomla", "Joomla!", "6.0.1", endless, fixed, dated)
    judged = ProductData(db, "Joomla", "Joomla!", "6.0.1").judge_all("known", None)
    assert judged["CVE-2007-5065"][0].label == "unconfirmed"   # shown, never "safe", not counted
    assert ProductData(db, "Joomla", "Joomla!", "1.5.3").judge_all("known", None)["CVE-2007-5065"][0].label == "affected"


def test_1_a_date_given_instead_of_a_version_is_not_a_huge_version(db):
    load(db, "osTicket", "osTicket", "1.18.4", cve("CVE-2022-32074", ("a:enhancesoft:osticket", "*", {"versionEndExcluding": "2022-05-19"})))
    assert ProductData(db, "osTicket", "osTicket", "1.18.4").judge_all("known", None)["CVE-2022-32074"][0].label == "unknown"


# ---- 2: Java updates ------------------------------------------------------------------------------

JRE = "a:oracle:jre"
JAVA = [cve("CVE-2015-2590", (JRE, "1.8.0:update33", {})),   # attacked years ago, fixed in 8u51
        cve("CVE-2019-2602", (JRE, "1.7.0:update211", {}), (JRE, "1.8.0:update202", {}), (JRE, "11.0.2", {})),
        cve("CVE-2018-3183", (JRE, "1.8.0:update181", {})),
        cve("CVE-2022-21476", (JRE, "8.0:update_321", {})),   # NVD's other way of writing it
        cve("CVE-2014-0463", (JRE, "1.8.0", {}))]   # names Java 8 and no update at all
WAYS = ["8u202", "8 Update 202", "1.8.0_202", "1.8.0_202-b08", "8.0.2020.8", "8.0.202", "1.8.0-update202", "Java 8 Update 202", "8u202 (64-bit)"]


@pytest.mark.parametrize("version", WAYS)
def test_2_every_way_of_writing_a_java_update_is_the_same_version(version):
    assert editions.java_version(version) == "1.8.0_202"


@pytest.mark.parametrize("version, plain", [("8", "1.8.0"), ("1.8", "1.8.0"), ("17.0.9", "17.0.9"), ("11", "11"), ("7u80", "1.7.0_80"), ("21.0.5", "21.0.5")])
def test_2_other_java_versions(version, plain):
    assert editions.java_version(version) == plain


def java(db, version):
    load(db, "Oracle", "Java (JRE)", version, *JAVA)
    return {c: m.label for c, (m, _, _) in ProductData(db, "Oracle", "Java (JRE)", version).judge_all("known", None).items()}


def test_2_an_update_is_compared_with_the_update_the_list_names(db):
    labels = java(db, "8u202")
    assert labels["CVE-2015-2590"] == labels["CVE-2018-3183"] == "not_affected"
    assert labels["CVE-2019-2602"] == labels["CVE-2022-21476"] == "affected"
    assert java(db, "8u33")["CVE-2015-2590"] == java(db, "8u20")["CVE-2015-2590"] == "affected"


def test_2_an_update_the_list_does_not_spell_out_never_becomes_safe(db):
    assert java(db, "8u202")["CVE-2014-0463"] == "unknown"      # only "Java 8": from which update on it is fixed is not said
    assert java(db, "8u182")["CVE-2018-3183"] == "possibly_affected"   # 8u181 and 8u182 came out on the same day
    assert java(db, "8u191")["CVE-2018-3183"] == "not_affected"


def test_2_java_8_without_its_update_is_only_the_beginning_of_a_version(db):
    labels = java(db, "8")
    assert labels["CVE-2019-2602"] == labels["CVE-2015-2590"] == "possibly_affected"
    row = status(db, "Oracle", "Java (JRE)", "8")
    assert row["kev"] == 0 and row["status"] == "out_of_support"


# ---- 8: Exchange builds ----------------------------------------------------------------------------

EXCHANGE = [cve("CVE-2021-26855", ("a:microsoft:exchange_server", "2016:cumulative_update_19", {})),
            cve("CVE-2024-26198", ("a:microsoft:exchange_server", "2016:cumulative_update_23", {}), ("a:microsoft:exchange_server", "2019:cumulative_update_14", {})),
            cve("CVE-2026-118208", ("a:microsoft:exchange_server_subscription_edition", "*", {"versionEndExcluding": "15.02.2562.057"}))]


@pytest.mark.parametrize("build, year", [("15.1.2507.6", "2016"), ("15.01.2507.006", "2016"), ("Version 15.1 (Build 2507.6)", None), ("15.2.1748.10", "2019"),
                                         ("15.0.1497.2", "2013"), ("14.3.123.4", "2010"), ("2016", "2016"), ("2019 CU14", "2019")])
def test_8_a_build_belongs_to_its_year(build, year):
    assert editions.exchange_release("Exchange Server", build)[0] == year


@pytest.mark.parametrize("build, year", [("15.1.2507.6", "2016"), ("15.1.2507.63", "2016"), ("15.2.1748.10", "2019")])
def test_8_a_build_never_shows_less_danger_than_its_year(db, build, year):
    load(db, "Microsoft", "Exchange Server", build, *EXCHANGE)
    by_build, by_year = (ProductData(db, "Microsoft", "Exchange Server", v).judge_all("known", None) for v in (build, year))
    assert {c: m.label for c, (m, _, _) in by_build.items()} == {c: m.label for c, (m, _, _) in by_year.items()}
    row = status(db, "Microsoft", "Exchange Server", build)
    assert row["status"] == "out_of_support" and row["problems"] >= 1 and row["eol"]["eol_date"] == "2025-10-14"


def test_8_the_subscription_edition_is_compared_by_build_and_still_supported(db):
    load(db, "Microsoft", "Exchange Server", "15.2.2562.17", *EXCHANGE)
    assert ProductData(db, "Microsoft", "Exchange Server", "15.2.2562.17").judge_all("known", None)["CVE-2026-118208"][0].label == "affected"
    assert ProductData(db, "Microsoft", "Exchange Server", "15.2.2562.60").judge_all("known", None)["CVE-2026-118208"][0].label == "not_affected"
    assert eol.lookup("microsoft-exchange-server", "Exchange Server", "15.2.2562.17") is None
    assert eol.lookup("microsoft-exchange-server", "Exchange Server", "Subscription Edition") is None


# ---- 9: support end dates ---------------------------------------------------------------------------

ON = date(2027, 1, 2)


@pytest.mark.parametrize("vendor, product, version, ended", [
    ("Microsoft", "SQL Server", "2014", "2024-07-09"), ("Microsoft", "SQL Server", "12.0.6024.0", "2024-07-09"), ("Microsoft", "SQL Server", "2008 R2", "2019-07-09"),
    ("Microsoft", "SQL Server", "10.50.6000.34", "2019-07-09"), ("PostgreSQL", "PostgreSQL", "13.4", "2025-11-13"), ("PostgreSQL", "PostgreSQL", "14", "2026-11-12"),
    ("Synology", "DiskStation Manager", "6.2.4-25556", "2024-10-01"), ("Synology", "DiskStation Manager", "DSM 6.2", None),
    ("Sophos", "Sophos Firewall", "19.5.0", "2025-04-30"), ("Sophos", "Sophos UTM", "9.720", "2026-06-30"), ("SonicWall", "SonicOS", "6.5.4.5", "2025-02-04"),
    ("", "Node.js", "18.20.1", "2025-04-30"), ("Apache", "Log4j", "1.2.17", "2015-10-15"), ("Microsoft", "SharePoint Server", "2016", "2026-07-14")])
def test_9_versions_whose_support_ended(vendor, product, version, ended):
    found = eol.software_eol(vendor, product, version, ON)
    assert (found and found["state"] == "ended" and found["eol_date"]) == ended
    assert ended is None or found["source"].startswith("https://")


@pytest.mark.parametrize("vendor, product, version", [
    ("Microsoft", "SQL Server", "2022"), ("PostgreSQL", "PostgreSQL", "17.2"), ("Synology", "DiskStation Manager", "7.2.2"), ("SonicWall", "SonicOS", "6.5.5.1"),
    ("SonicWall", "SonicOS", "6.5"), ("SonicWall", "SonicOS", "7"), ("Sophos", "Sophos Firewall", "19.0.2"), ("Sophos", "Sophos Firewall", "22.0.2"),
    ("Oracle", "Java (JRE)", "17.0.9"), ("Microsoft", ".NET Framework", "4.0.30319"), ("Microsoft", ".NET Framework", "4.8")])
def test_9_versions_that_are_or_may_be_supported_are_not_called_ended(vendor, product, version):
    found = eol.software_eol(vendor, product, version, ON)
    assert found is None or found["state"] != "ended"


def test_9_no_branch_has_two_dates_and_every_date_is_real():
    seen = set()
    for rule in eol.rules():
        key = (rule["entry"], (rule.get("cycle") or "").lower())
        assert key not in seen, key
        seen.add(key)
        date.fromisoformat(rule["eol"])
