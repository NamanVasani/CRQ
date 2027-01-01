"""User test, Jan 2027: CRQ must never say that a system is safe unless it was fully checked.

Each test names the finding of the user test it guards (C1-C5, H1-H8, M…). No internet: NVD and FIRST answers are made here.
"""
import itertools
import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

import hypothesis
import pytest
from fastapi import HTTPException
from hypothesis import given, strategies as st
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

import app.api.customer as customer_api
from app import backup
from app.customer import actions, alerts as plain, confirm, insurer
from app.customer.summary import LEFT_OUT, summary
from app.db.models import Alert, Asset, CVEIntel, VulnRange
from app.intel import adapters, editions, findings, lookup, names, ranges, scores, software_status, unbounded
from app.intel.exactness import KnownReleases, readable
from app.intel.software_status import asset_status
from app.intel.versions import ClearCheck, match_cve
from app.inventory import editing
from app.inventory.csv_import import read_lines
from app.inventory.upload import plan_columns
from app.services import alerts as alert_service, assessment
from tests.fake_request import OWNER, VIEWER
from tests.other_names import load_other_names

WORDPRESS, FORTIOS = "cpe:2.3:a:wordpress:wordpress", "cpe:2.3:o:fortinet:fortios"
READER, READER_DC = "cpe:2.3:a:adobe:acrobat_reader", "cpe:2.3:a:adobe:acrobat_reader_dc"
NGINX, NGINX_OS = "cpe:2.3:a:f5:nginx", "cpe:2.3:a:f5:nginx_open_source"


def cve(number, *matches):
    """One CVE as NVD writes it. matches: (cpe, {"start", "before", "until", "exact"})."""
    listed = []
    for cpe, rule in matches:
        row = {"vulnerable": True, "criteria": f"{cpe}:{rule.get('exact', '*')}:*:*:*:*:*:*:*"}
        for key, name in (("start", "versionStartIncluding"), ("before", "versionEndExcluding"), ("until", "versionEndIncluding")):
            if key in rule:
                row[name] = rule[key]
        listed.append(row)
    return {"cve": {"id": number, "lastModified": "2026-12-30T00:00:00", "configurations": [{"nodes": [{"operator": "OR", "cpeMatch": listed}]}],
                    "metrics": {"cvssMetricV31": [{"type": "Primary", "cvssData": {"version": "3.1", "baseScore": 9.8,
                                "vectorString": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}}]}}}


def nvd(*cves):
    return {"vulnerabilities": list(cves), "timestamp": "2026-12-31T00:00:00"}


def load(db, cpe, *cves):
    ranges.load_product(db, cpe, nvd(*cves))
    db.commit()


def score(db, *cves, epss=0.5, kev=False):
    for number in cves:
        row = db.get(CVEIntel, number) or CVEIntel(cve_id=number, updated_at="")
        row.epss, row.epss_at, row.kev, row.kev_date_added = epss, "2026-12-31T00:00:00+00:00", kev, "2026-12-01" if kev else ""
        row.cvss, row.cvss_version = 9.8, "3.1"
        db.add(row)
    db.commit()


def save_kev(*cves, days_ago=0, fetched_at=None):
    """The saved copy of CISA's list (real list: always well over a thousand; here one other entry is enough)."""
    when = fetched_at or (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    path = adapters.cache_path("kev", "catalog")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"source": "kev", "key": "catalog", "fetched_at": when, "source_date": None, "data": {
        "vulnerabilities": [{"cveID": number, "dateAdded": "2026-12-01"} for number in cves]}}))
    software_status._kev_memo.clear()


def add(db, name, product, version, vendor="", org_id=1):
    asset, errors, _ = editing.save_asset(db, org_id, {
        "name": name, "asset_type": "server", "criticality_tier": "high", "internet_facing": "yes",
        "loss_low_inr": 100000, "loss_likely_inr": 500000, "loss_high_inr": 2000000,
        "software": [{"vendor": vendor, "product": product, "version": version}]})
    assert not errors, errors
    assessment.recalculate_risk(db, org_id=org_id)
    return asset["id"]


def status(db, asset_id):
    db.expire_all()
    return asset_status(db, db.get(Asset, asset_id))["software"][0]


def body(response):
    return json.loads(response.body) if hasattr(response, "body") else response


# ---------- C1: unknown is not safe ----------
@pytest.mark.parametrize("word", ["latest", "new", "DC", "updated", "?"])
def test_c1_a_word_is_not_a_version(empty_db, word):
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})))
        row = status(db, add(db, "Site", "WordPress", word))
        assert row["status"] == "version_needed" and "WordPress admin" in row["advice"]
    assert not readable(word)


def test_c1_a_problem_that_cannot_be_compared_is_said_and_never_called_clear(empty_db):
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})), cve("CVE-2026-1002", (WORDPRESS, {"exact": "trunk-build"})))
        asset_id = add(db, "Site", "WordPress", "7.1.5")
        row = status(db, asset_id)
        assert (row["status"], row["unknown"]) == ("partly_checked", 1)
        assert "could not be checked" in row["label"] and row["status"] != "checked_ok"
        # every reader of the status agrees: no report counts it as fully checked
        groups = insurer.software_summary(db, 1)
        assert groups["checked"] == 0 and groups["partly"] == 1
        assert "no known problems" not in json.dumps(actions.action_plan(db, 1)).lower()


def test_c1_fully_checked_and_clear_still_says_so(empty_db):
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})))
        assert status(db, add(db, "Site", "WordPress", "7.1.5"))["status"] == "checked_ok"


def test_c1_a_list_nvd_stopped_keeping_up_proves_nothing(empty_db):
    """IIS: NVD has filed nothing under its own name since 2017; the newer problems are under Windows."""
    iis = "cpe:2.3:a:microsoft:internet_information_services"
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})))
        load(db, iis, cve("CVE-2017-7269", (iis, {"exact": "6.0"})))
        row = status(db, add(db, "Web server", "Internet Information Services", "10.0", "Microsoft"))
        assert row["status"] == "cant_check" and "since 2017" in row["advice"]


def test_c1_a_range_without_a_first_version_can_be_compared():
    rules = [{"product": READER_DC, "version_start": "-", "version_end": "18.009.20050", "end_including": True}]
    assert match_cve("26.002.21901", rules).label == "not_affected" and match_cve("17.1.1", rules).label == "affected"


def test_c1_free_nginx_is_not_compared_with_nginx_plus_numbers(empty_db):
    with Session(empty_db) as db:
        load(db, NGINX, cve("CVE-2026-41741", (NGINX, {"start": "1.1.3", "until": "1.22.0"}), (NGINX, {"start": "r22", "until": "r27"})),
             cve("CVE-2026-41999", (NGINX, {"start": "r30", "until": "r31"})))
        load(db, NGINX_OS, cve("CVE-2026-42945", (NGINX_OS, {"start": "0.6.27", "before": "1.30.1"})))
        assert status(db, add(db, "New", "nginx", "1.31.0", "F5"))["unknown"] == 1   # only the one that has Plus numbers alone
        old = status(db, add(db, "Old", "nginx", "1.28.0", "F5"))
        assert old["status"] == "out_of_support" and old["cve_ids"] == ["CVE-2026-42945"]   # listed under nginx's second NVD name


# ---------- C2: ready = the product's own full list ----------
def test_c2_stray_rows_from_another_download_do_not_count_as_checked(empty_db):
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1003", (WORDPRESS, {"before": "1.0"}), (FORTIOS, {"before": "1.0"})))
        db.add(VulnRange(cve_id="CVE-2026-1003", source="nvd", record_id="x", product=FORTIOS, version_end="1.0", start_including=True,
                         end_including=False, all_versions=False, loaded_at="x"))
        db.commit()
        asset_id = add(db, "Firewall", "FortiOS", "7.4.9")
        assert not lookup.has_ranges(db, FORTIOS)
        assert status(db, asset_id)["status"] == "not_checked"
        lookup.state[FORTIOS] = "queued"
        assert status(db, asset_id)["status"] == "checking"
        load(db, FORTIOS, cve("CVE-2026-1003", (FORTIOS, {"before": "1.0"})))
        load_other_names(db, FORTIOS)
        assessment.recalculate_risk(db, org_id=1)
        assert status(db, asset_id)["status"] == "checked_ok"


def test_c2_adding_software_queues_every_nvd_name_at_once(empty_db):
    with Session(empty_db) as db:
        add(db, "PC", "Acrobat Reader", "23.001.20093", "Adobe")
        assert set(lookup.state) == {READER, READER_DC}


def test_c2_an_old_database_with_full_data_is_not_downloaded_again(empty_db, monkeypatch):
    """Before migration 0024 nothing said which lists were complete: the saved copy proves it, without NVD."""
    answer = nvd(cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})), cve("CVE-2026-1004", (WORDPRESS, {"before": "6.7"})))
    with Session(empty_db) as db:
        load(db, WORDPRESS, *answer["vulnerabilities"])
        add(db, "Site", "WordPress", "6.8.1")
        db.execute(text("DELETE FROM product_downloads"))
        db.commit()
        adapters.write_cache(adapters.FeedResult(answer, "nvd", "2026-12-31T00:00:00+00:00", None), f"product-{WORDPRESS}")
        rows = db.scalars(select(VulnRange.id).order_by(VulnRange.id)).all()
        monkeypatch.setattr(adapters, "nvd_product", lambda cpe: pytest.fail("asked NVD again"))
        assert lookup.prepare(db) == [] and lookup.has_ranges(db, WORDPRESS)
        assert db.scalars(select(VulnRange.id).order_by(VulnRange.id)).all() == rows   # noted, not loaded a second time


# ---------- C3: attack scores ----------
def many(db, count):
    answer = nvd(*(cve(f"CVE-2026-{2000 + n}", (WORDPRESS, {"before": "6.8.3"})) for n in range(count)))
    adapters.write_cache(adapters.FeedResult(answer, "nvd", "2026-12-31T00:00:00+00:00", None), f"product-{WORDPRESS}")
    load(db, WORDPRESS, *answer["vulnerabilities"])


def first(answers, fail_after=None):
    def epss(batch):
        if fail_after is not None and len(answers) >= fail_after:
            raise adapters.FeedError("EPSS: no internet")
        answers.append(list(batch))
        return adapters.FeedResult({number: 0.4 for number in batch}, "epss", "2026-12-31T00:00:00+00:00", "2026-12-31")
    return epss


def test_c3_scores_come_in_batches_and_the_figure_waits_for_them(empty_db, monkeypatch):
    asked = []
    with Session(empty_db) as db:
        many(db, 250)
        add(db, "Site", "WordPress", "6.8.1")
        before = summary(db, 1)
        assert before["figure"]["state"] == "partial" and before["figure"]["scores_missing"] == 250
        assert before["level"] == "Not complete" and "at least" in before["expected_loss_words"]
        monkeypatch.setattr(scores, "_running", True)
        now = summary(db, 1)
        assert "still working this out" in now["expected_loss_words"]
        assert now["biggest_risk"] is None and now["no_biggest"] == "still working this out"   # never "nothing big found"
        monkeypatch.setattr(scores, "_running", False)
    monkeypatch.setattr(adapters, "epss", first(asked))
    monkeypatch.setattr(scores, "_kev_list", dict)
    assert scores.fetch() == [1]
    assert [len(batch) for batch in asked] == [100, 100, 50]
    with Session(empty_db) as db:
        after = summary(db, 1)
        assert after["figure"]["state"] == "ready" and after["expected_loss"] > before["expected_loss"]
        assert db.get(CVEIntel, "CVE-2026-2000").cvss == 9.8   # from the product's saved copy, NVD is not asked per problem
    assert scores.fetch() == []   # answered once, not asked again


def test_c3_offline_half_way_keeps_what_arrived_and_says_what_is_missing(empty_db, monkeypatch):
    with Session(empty_db) as db:
        many(db, 250)
        add(db, "Site", "WordPress", "6.8.1")
    monkeypatch.setattr(adapters, "epss", first([], fail_after=1))
    monkeypatch.setattr(scores, "_kev_list", dict)
    with pytest.raises(adapters.FeedError):
        scores.fetch()
    with Session(empty_db) as db:
        figure = summary(db, 1)["figure"]
        assert (figure["state"], figure["scores_missing"]) == ("partial", 150)
        assert "a download did not work" in figure["words"]


# ---------- C4: many people at once ----------
def test_c4_other_businesses_read_and_write_during_a_500_row_import(empty_db, monkeypatch):
    from tests.test_csv1_upload import save, start, wait
    with Session(empty_db) as db:
        assert db.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})))
        add(db, "Other shop", "WordPress", "6.8.1", org_id=2)
    lines = ["System name,Software name,Version"] + [f"PC {n},WordPress,6.{n % 9}.{n % 4}" for n in range(500)]
    job = wait(start("\n".join(lines).encode())[1]["id"], ("preview", "error"))
    errors, slowest, stop = [], [0.0], threading.Event()

    def other_business():
        number = 0
        while not stop.is_set():
            began = time.time()
            try:
                with Session(empty_db) as db:
                    summary(db, 2)
                    editing.save_asset(db, 2, {"name": f"Till {number}", "asset_type": "server", "criticality_tier": "low",
                                               "internet_facing": "no", "software": []})
                number += 1
            except Exception as error:   # noqa: BLE001 - any error at all is a failure here
                errors.append(repr(error)[:200])
            slowest[0] = max(slowest[0], time.time() - began)
            time.sleep(0.02)

    threads = [threading.Thread(target=other_business) for _ in range(2)]
    for thread in threads:
        thread.start()
    done = save(job["id"])
    stop.set()
    for thread in threads:
        thread.join()
    assert errors == []
    assert done["state"] == "done" and done["result"]["saved_systems"] == 500, done["error"]
    with Session(empty_db) as db:
        assert db.scalar(select(func.count()).select_from(Asset).where(Asset.org_id == 1)) == 500


def test_c4_nobody_waits_while_the_risk_is_calculated(empty_db, tmp_path, monkeypatch):
    """The cause of "database is locked": matching and simulation ran inside one long write transaction. Now another person can write
    (without waiting at all) at the moment any system is being calculated."""
    tries = []

    def checked(real):
        return lambda *args, **kwargs: (can_write(), real(*args, **kwargs))[1]

    def can_write():
        other = sqlite3.connect(tmp_path / "test.db", timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")
            tries.append("free")
        except sqlite3.OperationalError as error:
            tries.append(str(error))
        other.close()

    with Session(empty_db) as db:
        db.add(VulnRange(cve_id="CVE-2026-1003", source="nvd", record_id="x", product="cpe:2.3:o:fortinet:fortios", version_end="9.0",
                         start_including=True, end_including=False, all_versions=False, loaded_at="x"))
        for name in ("First", "Another", "One more"):
            add(db, name, "WordPress", "6.8.1")
        monkeypatch.setattr(assessment, "quantify_risk", checked(assessment.quantify_risk))   # the simulation
        monkeypatch.setattr(findings, "match_cve", checked(findings.match_cve))   # and the matching with the public list
        add(db, "Second", "FortiOS", "7.4.1")
        add(db, "Third", "FortiOS", "7.4.2")
    assert set(tries) == {"free"} and len(tries) >= 4


def test_c4_nobody_waits_while_cert_in_notes_are_downloaded(empty_db, tmp_path, monkeypatch):
    """Found in the first-day test: the nightly CERT-In step kept the database locked for its whole six-minute download."""
    from app.intel import certin
    tries = []

    def page(url):
        other = sqlite3.connect(tmp_path / "test.db", timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")
            tries.append("free")
        except sqlite3.OperationalError as error:
            tries.append(str(error))
        other.close()
        return url
    monkeypatch.setattr(certin, "get", page)
    monkeypatch.setattr(certin, "parse_list", lambda url: [{"civn_id": "CIVN-2026-0003", "date": "2026-12-30"}] if "CIVN" not in url else [])
    monkeypatch.setattr(certin, "years_to_read", lambda today: [2026])
    monkeypatch.setattr(certin, "parse_note", lambda text_of, civn: {
        "civn_id": civn, "date": "2026-12-30", "title": "t", "severity": "HIGH", "affected": [], "cves": [], "overview": "", "solution": "",
        "solution_url": "", "url": ""})
    with Session(empty_db) as db:
        assert len(certin.fetch_new(db)) == 3
    assert set(tries) == {"free"} and len(tries) == 4


def test_c2_a_download_cut_short_goes_on_where_it_stopped(monkeypatch):
    """A big list (Chrome: five pages) started from the first page again after every NVD error, and so never finished."""
    asked, broken = [], [True]

    def page(params):
        asked.append(params["startIndex"])
        if params["startIndex"] == 2 and broken:
            broken.clear()
            raise adapters.FeedError("NVD: HTTP Error 500")
        number = params["startIndex"]
        return {"vulnerabilities": [cve(f"CVE-2026-{number}", (WORDPRESS, {}))], "resultsPerPage": 1, "totalResults": 4}
    monkeypatch.setattr(adapters, "_nvd_get", page)
    with pytest.raises(adapters.FeedError):
        adapters.nvd_product(WORDPRESS)
    found = adapters.nvd_product(WORDPRESS).data["vulnerabilities"]
    assert asked == [0, 1, 2, 2, 3] and [item["cve"]["id"] for item in found] == [f"CVE-2026-{n}" for n in range(4)]


def test_c4_a_problem_after_saving_is_not_reported_as_nothing_saved(empty_db, monkeypatch):
    from tests.test_csv1_upload import save, start, wait

    def broken(*args, **kwargs):
        raise RuntimeError("the calculation stopped")
    job = wait(start(b"System name,Software name,Version\nSite,WordPress,6.8.1\n")[1]["id"], ("preview", "error"))
    monkeypatch.setattr(assessment, "recalculate_risk", broken)
    done = save(job["id"])
    assert done["state"] == "done" and done["result"]["saved_systems"] == 1 and done["result"]["note"]
    with Session(empty_db) as db:
        assert db.scalar(select(func.count()).select_from(Asset)) == 1


def test_c4_only_the_changed_business_is_recalculated(empty_db):
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})))
        other = add(db, "Other shop", "WordPress", "6.8.1", org_id=2)
        stamp = db.get(Asset, other).updated_at
        time.sleep(0.01)
        add(db, "Mine", "WordPress", "6.8.1", org_id=1)
        db.expire_all()
        assert db.get(Asset, other).updated_at == stamp


def test_c4_a_backup_of_a_running_database_is_one_complete_file(tmp_path):
    """WAL keeps the newest changes in a second file: a plain file copy misses them, the backup must not."""
    live, copy = tmp_path / "live.db", tmp_path / "copy.db"
    con = sqlite3.connect(live)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (n INTEGER)")
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.executemany("INSERT INTO t VALUES (?)", [(n,) for n in range(1000)])
    con.commit()   # only in live.db-wal, and the database is still open
    backup._copy(live, copy)
    (tmp_path / "moved").mkdir()
    moved = copy.rename(tmp_path / "moved" / "copy.db")   # this one file alone
    assert not (tmp_path / "copy.db-wal").exists()
    check = sqlite3.connect(moved)
    assert check.execute("SELECT count(*) FROM t").fetchone()[0] == 1000
    assert check.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    check.close()
    con.close()


# ---------- C5: every NVD name of a product ----------
def test_c5_reader_is_checked_under_both_names(empty_db):
    with Session(empty_db) as db:
        load(db, READER, cve("CVE-2026-1101", (READER, {"before": "20.0"})))
        asset_id = add(db, "PC", "Acrobat Reader", "2023.001.20093", "Adobe")
        assert status(db, asset_id)["status"] == "not_checked"   # one of two lists is not enough
        load(db, READER_DC, cve("CVE-2023-26369", (READER_DC, {"start": "15.007.20033", "until": "23.003.20284"})))
        score(db, "CVE-2023-26369", kev=True)
        assessment.recalculate_risk(db, org_id=1)
        row = status(db, asset_id)
        assert row["cve_ids"] == ["CVE-2023-26369"] and row["kev"] == 1


def test_c5_split_products_know_all_their_names():
    for vendor, product, expected in (("Oracle", "Java (JRE)", "cpe:2.3:a:oracle:jdk"), ("F5", "nginx", NGINX_OS),
                                      ("Oracle", "MySQL", "cpe:2.3:a:oracle:mysql_server"), ("Docker", "Docker Engine", "cpe:2.3:a:mobyproject:moby")):
        assert expected in names.match(vendor, product).cpes, product
    server = names.match("Microsoft", "Windows Server 2019")
    assert editions.cpes(server, "Windows Server 2019", "10.0.17763.6532") == ("cpe:2.3:o:microsoft:windows_server_2019",)
    eleven = names.match("Microsoft", "Windows 11")
    assert editions.cpes(eleven, "Windows 11", "26100.4946") == ("cpe:2.3:o:microsoft:windows_11_24h2",)
    assert editions.cpes(eleven, "Windows 11", "24H2") == ()   # the release name says nothing about its monthly updates


# ---------- H1: replaced by a product with another name ----------
def test_h1_windows_10_can_become_windows_11(empty_db):
    with Session(empty_db) as db:
        asset_id = add(db, "Reception PC", "Windows 10", "22H2", "Microsoft")
    task = next(t for t in body(customer_api.action_plan(OWNER))["tasks"] if t.get("asset_id") == asset_id and "Windows" in t["task"])
    assert "microsoft-windows-11" in [item["entry_id"] for item in task["pick"]["replacements"]]
    answer = body(customer_api.action_version(OWNER, {"key": task["key"], "version": "25H2", "replace_with": "microsoft-windows-11"}))
    assert answer["ok"], answer
    with Session(empty_db) as db:
        software = db.get(Asset, asset_id).software[0]
        assert ("Windows 11" in software.product, software.version) == (True, "25H2")
        assert asset_status(db, db.get(Asset, asset_id))["status"] != "out_of_support"


@pytest.mark.parametrize("name, later", [("Microsoft Windows 10", "Microsoft Windows 11 (2)"), ("Microsoft Windows 10 (3)", "Microsoft Windows 11 (2)"),
                                         ("Windows 10 at reception", "Windows 10 at reception")])
def test_h1_only_a_name_crq_made_follows_the_new_product(empty_db, name, later):
    with Session(empty_db) as db:
        add(db, "Microsoft Windows 11", "Tally", "7")
        asset_id = add(db, name, "Windows 10", "22H2", "Microsoft")
    task = next(t for t in body(customer_api.action_plan(OWNER))["tasks"] if t.get("asset_id") == asset_id and "Windows" in t["task"])
    assert body(customer_api.action_version(OWNER, {"key": task["key"], "version": "25H2", "replace_with": "microsoft-windows-11"}))["ok"]
    with Session(empty_db) as db:
        assert db.get(Asset, asset_id).name == later


# ---------- H2: very old entries without an end ----------
def rule(**values):
    return {"product": WORDPRESS, "version_exact": None, "version_start": None, "version_end": None, "end_including": False,
            "start_including": True, "all_versions": False, **values}


def test_h2_an_old_entry_for_every_version_is_shown_but_does_not_block(empty_db):
    save_kev("CVE-2021-44228")
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2007-2627", (WORDPRESS, {})), cve("CVE-2024-1001", (WORDPRESS, {"before": "6.4.3"})))
        new = status(db, add(db, "New", "WordPress", "7.1.5"))
        assert new["status"] == "partly_checked" and new["problems"] == 0 and new["old_entries"] == ["CVE-2007-2627"]
        assert "CVE-2007-2627" in new["advice"] and new["label"] == "No known problems found, but 1 very old entry can't be confirmed"
        old = status(db, add(db, "Old", "WordPress", "4.0.1"))
        assert "CVE-2007-2627" in old["cve_ids"]   # not proven to be released later: still a problem


def test_h2_a_new_or_attacked_entry_for_every_version_still_counts():
    later = {"CVE-2026-2": [rule(version_end="6.4.3")]}
    fresh = unbounded.soften({"CVE-2024-1": [rule(all_versions=True)], **later}, set())
    assert fresh["CVE-2024-1"][0]["all_versions"]
    attacked = unbounded.soften({"CVE-2007-1": [rule(all_versions=True)], **later}, {"CVE-2007-1"})
    assert attacked["CVE-2007-1"][0]["all_versions"]


def test_h2_an_unreadable_release_in_an_old_entry_does_not_block_a_new_version(empty_db):
    save_kev("CVE-2021-44228")
    php = "cpe:2.3:a:php:php"
    listed = (cve("CVE-2006-3017", (php, {"until": "4.4.2"}), (php, {"exact": "pl1"})), cve("CVE-2024-1", (php, {"before": "8.3.1"})))
    with Session(empty_db) as db:
        load(db, php, *listed)
        load_other_names(db, php)
        new = status(db, add(db, "New", "PHP", "8.4.29"))
        assert (new["status"], new["unknown"], new["old_entries"]) == ("partly_checked", 0, ["CVE-2006-3017"])
        assert status(db, add(db, "Old", "PHP", "5.6.1"))["unknown"] == 1   # not proven to be younger: said, not hidden
        load(db, php, *listed[1:], cve("CVE-2026-3017", (php, {"until": "4.4.2"}), (php, {"exact": "pl1"})))
        recent = status(db, add(db, "New 2", "PHP", "8.4.28"))   # a recent entry still counts as "could not be checked"
        assert (recent["status"], recent["unknown"], recent["old_entries"]) == ("partly_checked", 1, [])


# ---------- H3: the beginning of a version ----------
def test_h3_a_rough_version_is_possible_and_never_attacked_now_as_a_fact(empty_db):
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"start": "6.8", "before": "6.8.3"})))
        score(db, "CVE-2026-1001", kev=True)
        rough, exact, fixed = (add(db, name, "WordPress", version) for name, version in (("A", "6.8"), ("B", "6.8.0"), ("C", "6.8.13")))
        row = status(db, rough)
        assert (row["status"], row["kev"], row["kev_possible"]) == ("possible", 0, 1) and "only the beginning" in row["advice"]
        assert (status(db, exact)["status"], status(db, exact)["kev"]) == ("problems", 1)
        assert status(db, fixed)["status"] == "checked_ok"
        tasks = {t["asset_id"]: t["task"] for t in actions.action_plan(db, 1)["tasks"] if t.get("asset_id")}
        assert "version" in tasks[rough].lower() and tasks[exact].startswith("Update")


def test_h3_which_versions_are_only_a_beginning():
    known = KnownReleases(["6.8.13", "7.2", "159.0.8154.113"])
    assert known.is_branch("6.8") and known.is_branch("159") and not known.is_branch("6.8.0") and not known.is_branch("7.2")


def test_h3_a_synology_build_stands_only_for_its_own_updates():
    def label(version, end, **more):
        return match_cve(version, [{"product": DSM, "version_end": end, "end_including": False, **more}], branch=True).label
    assert label("7.1-42661", "7.1-42661") == "not_affected"
    assert label("7.1-42661", "7.1-42661-4") == "possibly_affected"
    assert label("7.1-42661", "7.1.1-42962-2") == "affected"
    exact = [{"product": DSM, "version_end": "7.1.1-42962-2", "end_including": False}]
    assert match_cve("7.1-42661-4", exact).label == "affected"   # was read as 7.1.42661, newer than 7.1.1: falsely safe
    assert match_cve("7.2-64570", exact).label == "not_affected"


def test_h3_the_list_offers_patch_releases():
    from tests.test_fix_m1 import products
    lists = {p["product"]: p["versions"] for p in products()}
    for product, longer in (("WordPress", 3), ("FortiOS", 3), ("PHP", 3), ("Chrome", 4), ("DiskStation Manager", 4)):
        newest = next(v for v in lists[product] if v.count(".") + v.count("-") + 1 >= longer)
        assert lists[product].index(newest) <= 1, (product, lists[product][:5])


# ---------- H4: not checked yet is not "no list exists" ----------
def test_h4_a_product_crq_does_not_check_is_said_to_be_unchecked(empty_db):
    with Session(empty_db) as db:
        row = status(db, add(db, "CCTV", "IP Camera", "5.5", "Hikvision"))
        assert row["status"] == "cant_check" and "no public vulnerability list" not in row["advice"].lower()
    for vendor, product in (("Zoom", "Zoom Workplace"), ("Notepad++", "Notepad++"), ("Simon Tatham", "PuTTY")):
        assert names.match(vendor, product).cpe, product


# ---------- H5: a figure with parts left out ----------
def test_h5_without_business_details_the_dashboard_says_what_is_missing(empty_db):
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})))
        add(db, "Site", "WordPress", "7.1.5")
        data = summary(db, 1)
        assert data["level"] == "Not complete" and LEFT_OUT in data["figure"]["notes"] and data["figure"]["link"]
        assert data["set_turnover"] is True   # nothing is invented


# ---------- H7: the second system ----------
def test_h7_a_system_added_later_gets_its_own_alert(empty_db):
    with Session(empty_db) as db:
        load(db, FORTIOS, cve("CVE-2024-21762", (FORTIOS, {"start": "7.4.0", "before": "7.4.3"})))
        score(db, "CVE-2024-21762", kev=True)
        one = add(db, "Firewall 1", "FortiOS", "7.4.1")
        alert_service.attacked_now_alerts(db, org_id=1)
        db.commit()
        two = add(db, "Firewall 2", "FortiOS", "7.4.1")
        alert_service.attacked_now_alerts(db, org_id=1)
        db.commit()
        assert db.scalar(select(func.count()).select_from(Alert)) == 1   # one per problem …
        found = [a for a in plain.plain_alerts(1) if a["kind"] == "kev"]
        assert {i for a in found for i in a["asset_ids"]} == {one, two}   # … shown for both systems


def test_h3_an_alert_counts_only_what_is_certain():
    def row(number, label):
        alert = {"id": 1, "cve_id": number, "created_at": "2026-12-30", "messages_sent": 0, "source": "CISA", "date_added": "2026-12-01"}
        return alert, {"id": "A-1", "name": "Mac", "software": ["macOS 15"], "label": label}
    title = plain._kev_group({"key": "k", "asset": {"id": "A-1", "name": "Mac"}, "kind": "kev", "rows": [
        row("CVE-2026-1", "affected"), row("CVE-2026-2", "full_version_needed"), row("CVE-2026-3", "full_version_needed")]})["title"]
    assert "using a known problem in it, and perhaps 2 more" in title


# ---------- H8: the insurer report ----------
def test_h8_the_insurer_report_counts_only_what_was_fully_checked(empty_db):
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2026-1001", (WORDPRESS, {"before": "6.8.3"})))
        for name, product, version in (("A", "WordPress", "7.1.5"), ("B", "WordPress", "latest"), ("C", "FortiOS", "7.4.1"),
                                       ("D", "Tally Prime", "7.0")):
            add(db, name, product, version)
        statuses = [asset_status(db, asset)["status"] for asset in db.scalars(select(Asset))]
        assert sorted(statuses) == ["cant_check", "checked_ok", "not_checked", "version_needed"]
        found = insurer.software_summary(db, 1)
        assert found["checked"] == 1 and found["version"] == 1 and found["not_checked"] == 2


# ---------- Medium ----------
@pytest.mark.parametrize("separator", [";", "\t", ",", "|"])
def test_m_every_separator_excel_uses_is_understood(separator):
    rows = read_lines(f"Computer{separator}Software{separator}Ver\nPC 1{separator}WordPress{separator}6.8.1\n")
    assert rows[1] == ["PC 1", "WordPress", "6.8.1"]
    used, _, _ = plan_columns(rows[0])
    assert used == {"asset_name": 0, "product": 1, "version": 2}


def test_m_a_pdf_gets_advice_about_pdfs(empty_db):
    from tests.test_csv1_upload import start
    code, answer = start(b"%PDF-1.7 \x00\x01", "list.pdf")
    words = json.dumps(answer)
    assert "PDF" in words and "Excel" not in words.split("PDF")[0]


def test_m_a_wrong_current_password_says_so(empty_db):
    from app.auth import accounts
    with Session(empty_db) as db:
        user, errors = accounts.create_user(db, "a@example.in", "First-pass-123")
        assert not errors
        assert accounts.change_password(db, user, "First-pass-123", "First-pass-123")   # L7: the same one is refused


def test_m_free_updates_cost_nothing(empty_db):
    with Session(empty_db) as db:
        chrome = "cpe:2.3:a:google:chrome"
        load(db, chrome, cve("CVE-2026-1201", (chrome, {"before": "150.0.1.1"})))
        score(db, "CVE-2026-1201")
        asset_id = add(db, "PC", "Chrome", "120.0.6099.1", "Google")
        task = next(t for t in actions.action_plan(db, 1)["tasks"] if t.get("asset_id") == asset_id)
        assert task["cost_inr"] == 0 and "minutes" in task["time"]


def test_viewer_cannot_change_a_version(empty_db):
    with pytest.raises(HTTPException):
        customer_api.action_version(VIEWER, {"key": "x", "version": "1"})


# ---------- security review of this change: nothing may fail open ----------
HTTPD, DSM = "cpe:2.3:a:apache:http_server", "cpe:2.3:o:synology:diskstation_manager"


def agree(version, rules, branch=False):
    """match_cve's label, after checking that the fast path for safe versions gives the same answer."""
    label = match_cve(version, rules, branch=branch).label
    rough = match_cve(version, rules, rough=True).label
    assert ClearCheck({"CVE-1": rules}).clear(version) == (match_cve(version, rules).label in ("not_affected", "unconfirmed"))
    assert ClearCheck({"CVE-1": rules}).clear(version, rough=True) == (rough in ("not_affected", "unconfirmed"))
    return label


@pytest.mark.parametrize("version", ["2.4.49-5", "2.4.49-2023", "2.4.49-20230"])
@pytest.mark.parametrize("limit", [{"version_exact": "2.4.49"}, {"version_end": "2.4.49", "end_including": True}])
@pytest.mark.parametrize("branch", [False, True])
def test_a_package_revision_is_never_cleared_by_its_dash(version, limit, branch):
    assert agree(version, [{"product": HTTPD, **limit}], branch) == "possibly_affected"


@pytest.mark.parametrize("version, limit, label", [
    ("6.2-23739", {"version_exact": "6.2"}, "possibly_affected"),   # CVE-2021-3156 names the release, not a build
    ("6.2-23739-2", {"version_end": "6.2", "end_including": True}, "possibly_affected"),
    ("6.2.4-25556", {"version_exact": "6.2"}, "not_affected"),
    ("7.1-42661-4", {"version_end": "7.1.1-42962-2", "end_including": False}, "affected"),
    ("7.1.1-42962-2", {"version_end": "7.1.1-42962-2", "end_including": False}, "not_affected")])
def test_a_synology_build_is_cleared_only_by_a_limit_with_a_build(version, limit, label):
    assert agree(version, [{"product": DSM, **limit}]) == label


def test_an_attacked_entry_with_an_unreadable_release_stays_unknown():
    later = {"CVE-2026-2": [rule(version_end="6.4.3")]}
    entry = {"CVE-2006-1": [rule(version_exact="pl1"), rule(version_end="1.2")]}
    attacked = unbounded.soften({**entry, **later}, {"CVE-2006-1"})["CVE-2006-1"]
    assert agree("7.1", attacked) == "unknown"
    assert agree("7.1", unbounded.soften({**entry, **later}, set())["CVE-2006-1"]) == "unconfirmed"   # age is likely, not proof: shown, not "safe"


def test_an_affected_version_is_no_proof_of_age():
    """CVE-2026-2 may say "up to and including 4.9", a release from 2016: that says nothing about when 4.9 came out."""
    for proof in (rule(version_end="4.9", end_including=True), rule(version_exact="4.9")):
        softened = unbounded.soften({"CVE-2015-1": [rule(all_versions=True)], "CVE-2026-2": [proof]}, set())
        assert match_cve("4.9", softened["CVE-2015-1"]).label == "affected"


def test_mark_done_gives_the_same_answer_as_the_matcher(empty_db):
    with Session(empty_db) as db:
        load(db, HTTPD, cve("CVE-2026-49", (HTTPD, {"exact": "2.4.49"})), cve("CVE-2026-50", (HTTPD, {"before": "2.4.40"})))
        load(db, DSM, cve("CVE-2026-62", (DSM, {"exact": "6.2"})), cve("CVE-2026-63", (DSM, {"before": "7.1.1-42962-2"})))
        load_other_names(db, DSM)
        for name, product, vendor, old, still, safe in (("Web", "Apache HTTP Server", "Apache", "2.4.39", "2.4.49-5", "2.4.50"),
                                                        ("NAS", "DiskStation Manager", "Synology", "6.1", "6.2-23739", "7.1.1-42962-2")):
            asset = db.get(Asset, add(db, name, product, old, vendor))
            risky, fine = (confirm.preview(db, asset, asset.software[0], version) for version in (still, safe))
            assert risky["cves"] and not fine["cves"] and fine["verified"], name
            assert confirm.safe_target(db, asset, asset.software[0]) not in (still, None)


# ---------- the whole rule for old entries (app.intel.unbounded): every missing, unreadable, tied or stale input ----------
OLD = {"CVE-2007-1": [rule(all_versions=True)]}
UNREAD = {"CVE-2006-1": [rule(version_exact="pl1"), rule(version_end="1.2")]}
FIX = {"CVE-2026-2": [rule(version_end="6.4.3")]}


def old_label(grouped, attacked=frozenset(), version="7.1", entry="CVE-2007-1"):
    return agree(version, unbounded.soften(grouped, attacked)[entry])


def test_a_fix_counts_only_when_every_rule_at_the_newest_version_says_so():
    fix, affected = rule(version_end="6.4.3"), rule(version_end="6.4.3", end_including=True)
    assert old_label({**OLD, "CVE-2026-2": [fix, dict(fix)]}) == "unconfirmed"
    for tied in (affected, rule(version_exact="6.4.3"), rule(version_exact="6.4.3.0"), rule(version_end="6.4.3", end_including=None)):
        for rules in itertools.permutations([fix, tied, rule(version_end="5.0")]):
            assert old_label({**OLD, "CVE-2026-2": list(rules)}) == "affected"


def test_nothing_is_softened_when_the_attacked_list_is_not_known():
    for entry, hard in ((OLD, "affected"), (UNREAD, "unknown")):
        name = next(iter(entry))
        assert old_label({**entry, **FIX}, None, entry=name) == hard
        assert old_label({**entry, **FIX}, {name.lower()}, entry=name) == hard
        assert old_label({**entry, **FIX}, set(), entry=name) == "unconfirmed"


@pytest.mark.parametrize("grouped", [
    {**OLD}, {**OLD, "CVE-2026-2": []}, {**OLD, "CVE-2026-2": [rule(version_end="new")]}, {**OLD, "CVE-2026-2": [rule(version_start="2.0")]},
    {**OLD, "CVE-2026-2": [rule(version_end="6.4.3"), rule(all_versions=True)]}, {**OLD, "CVE-2011-2": [rule(version_end="6.4.3")]},
    {**OLD, "CVE-9999-2": [rule(version_end="6.4.3")]}, {**OLD, "GHSA-2026-2": [rule(version_end="6.4.3")]},
    {**OLD, **FIX, "CVE-2009-1": [rule(version_exact="2007")]}, {**OLD, **FIX, "GHSA-x": [rule(version_end="8")]},
    {"CVE-2007-1": [rule(all_versions=True), rule(version_end="9")], **FIX}, {"CVE-2007-1": [rule(all_versions=True, version_end="9")], **FIX}])
def test_an_old_entry_stays_a_problem_when_the_age_is_not_proven(grouped):
    assert old_label(grouped) == "affected"


def test_a_late_number_for_an_old_release_proves_nothing():
    """Live data: CVE-2025-25226 was fixed in Joomla 3.4.0 (2015), a version older than ones already named in 2019."""
    grouped = {"CVE-2015-1": [rule(all_versions=True)], "CVE-2025-2": [rule(version_end="3.4.0")],
               "CVE-2019-3": [rule(version_end="3.9.13", end_including=True)], "CVE-2020-4": [rule(version_end="3.9.15")]}
    assert [old_label(grouped, version=v, entry="CVE-2015-1") for v in ("3.4.0", "3.9.13", "3.9.15", "3", "5.1")] == [
        "affected", "affected", "unconfirmed", "possibly_affected", "unconfirmed"]


NAMES = st.sampled_from(["CVE-1999-5", "CVE-2006-1", "CVE-2007-1", "CVE-2011-4", "CVE-2012-5", "CVE-2019-3", "CVE-2025-2", "CVE-2026-2", "GHSA-x"])
TEXTS = st.sampled_from([None, "-", "pl1", "1.2", "2.0", "2.0-rc1", "3.9", "4.0.1", "6.4.3", "6.4.3.0", "2007"])
RULES = st.builds(rule, version_exact=TEXTS, version_start=TEXTS, version_end=TEXTS, end_including=st.sampled_from([True, False, None]),
                  start_including=st.booleans(), all_versions=st.sampled_from([True, True, False]),
                  condition=st.sampled_from([None, None, "only together with x"]), product=st.sampled_from([WORDPRESS, DSM]))
LISTS = st.dictionaries(NAMES, st.lists(RULES, max_size=3), max_size=7)


@hypothesis.settings(deadline=None, max_examples=400)
@given(LISTS, st.sets(NAMES), st.sampled_from(["1.0", "4.0.1", "6.4.3", "7.1", "7", "2019", "7.1-42661", "2.0-rc1", "new"]), st.booleans(), st.randoms())
def test_softening_never_makes_anything_safe(grouped, attacked, version, rough, random):
    plain = {name: match_cve(version, rules, rough=rough).label for name, rules in grouped.items()}
    assert unbounded.soften(grouped, None) == grouped
    soft = unbounded.soften(grouped, attacked)
    labels = {name: match_cve(version, rules, rough=rough).label for name, rules in soft.items()}
    for name, label in labels.items():
        assert label == plain[name] or (label == "unconfirmed" and name not in attacked and plain[name] != "not_affected")
    assert ClearCheck(soft).clear(version, rough=rough) == all(label in ("not_affected", "unconfirmed") for label in labels.values())
    names = random.sample(list(grouped), len(grouped))   # the order of CVEs and of their rows changes nothing
    mixed = unbounded.soften({name: random.sample(grouped[name], len(grouped[name])) for name in names}, attacked)
    assert {name: match_cve(version, rules, rough=rough).label for name, rules in mixed.items()} == labels


def test_the_attacked_list_must_be_there_recent_and_readable(empty_db):
    with Session(empty_db) as db:
        assert software_status.attacked_cves(db) is None   # never downloaded
        for wrong in ({"days_ago": 31}, {"days_ago": -3}, {"fetched_at": "yesterday"}):
            save_kev("CVE-2021-44228", **wrong)
            assert software_status.attacked_cves(db) is None
        save_kev()
        assert software_status.attacked_cves(db) is None   # CISA's list is never empty: this copy is broken
        score(db, "CVE-2007-2627", kev=True)
        save_kev("CVE-2021-44228", days_ago=29)
        assert software_status.attacked_cves(db) == {"CVE-2021-44228", "CVE-2007-2627"}   # with the ones stored before


def test_an_old_entry_follows_the_attacked_list(empty_db):
    """Checked again when the list arrives, gets too old, or swaps one entry for another (the same number of entries)."""
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2007-2627", (WORDPRESS, {})), cve("CVE-2024-1001", (WORDPRESS, {"before": "6.4.3"})))
        asset = add(db, "Shop", "WordPress", "7.1.5")

        def now():
            assessment.recalculate_risk(db, org_id=1)
            return status(db, asset)["status"]
        assert now() == "problems"   # no list yet: not softened
        save_kev("CVE-2021-44228")
        assert now() == "partly_checked"
        save_kev("CVE-2007-2627")
        assert now() == "problems"
        save_kev("CVE-2021-44228", days_ago=40)
        assert now() == "problems"


def test_the_insurer_page_never_counts_an_old_entry_as_fully_checked(empty_db):
    save_kev("CVE-2021-44228")
    with Session(empty_db) as db:
        load(db, WORDPRESS, cve("CVE-2007-2627", (WORDPRESS, {})), cve("CVE-2024-1001", (WORDPRESS, {"before": "6.4.3"})))
        add(db, "Shop", "WordPress", "7.1.5")
        assert insurer.STATUS_WORDS[status(db, db.query(Asset).one().id)["status"]] == "partly"
