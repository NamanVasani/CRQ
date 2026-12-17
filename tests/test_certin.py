"""CERT-In (Govt. of India) vulnerability notes: parser, nightly fetch, matching and cases 1-15.

Offline: real pages saved once from cert-in.org.in (tests/fixtures/certin: the 2026 year list, CIVN-2026-0612 Cisco and
CIVN-2026-0600 Apache Submarine) and one SYNTHETIC page in the real layout (a Tally note without CVEs)."""
import json
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.customer import priority
from app.customer.alerts import plain_alerts
from app.db.models import Alert, Asset, CertInNote, FeedStatus, Software
from app.intel import certin

FIXTURES = Path(__file__).parent / "fixtures" / "certin"
NOW = datetime(2026, 12, 17, 3, 15, tzinfo=timezone.utc)
CISCO_CVE = "CVE-2026-131530"


def page(name):
    return (FIXTURES / name).read_text(encoding="latin-1")


def parsed(civn, name=None):
    return certin.parse_note(page(name or f"{civn}.html"), civn)


def tally_note(**changes):
    note = parsed("CIVN-2026-0590", "CIVN-2026-0590-synthetic-tally.html")
    return {**note, **changes}


class Answer:
    def __init__(self, text):
        self.raw = text.encode("latin-1", "replace")
        self.headers = self

    def get_content_charset(self):
        return "iso-8859-1"

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def note_page(civn, day):
    """The real CIVN-2026-0600 layout with another ID and date (to test the walk down the numbers)."""
    return page("CIVN-2026-0600.html").replace("CIVN-2026-0600", civn).replace("December  10, 2026", day)


def fake_site(monkeypatch, pages=None, down=False, default=None):
    """Answers from saved pages; records every URL asked for and every pause."""
    asked, pauses = [], []

    def opener(request, timeout=None):
        url = request.full_url
        asked.append(url)
        assert "CRQ" in request.get_header("User-agent") and "@" not in request.get_header("User-agent")
        if down:
            raise urllib.error.URLError("timed out")
        if pages and url in pages:
            return Answer(pages[url])
        if default:
            return Answer(default(url))
        return Answer("<html><body>The requested URL is not found.</body></html>")
    monkeypatch.setattr(certin, "urlopen", opener)
    monkeypatch.setattr(certin, "sleep", pauses.append)
    return asked, pauses


def numbered_site(url):
    """Note N of 2026 was issued on a date that goes back one day every 5 notes from 16 Dec (0613)."""
    if "VLCODE=" not in url:
        return page("list_2026.html")
    civn = url.split("VLCODE=")[1]
    number = int(civn.rsplit("-", 1)[1])
    day = datetime.fromordinal(datetime(2026, 12, 16).toordinal() - (613 - number) // 5)
    return note_page(civn, day.strftime("%B %d, %Y"))


def add(engine, org_id, asset_id, product, version="", vendor="", cves=(), tier="high"):
    with Session(engine) as db:
        db.add(Asset(id=asset_id, name=f"{asset_id} system", asset_type="server", criticality_tier=tier, internet_facing=True,
                     org_id=org_id, software=[Software(vendor=vendor, product=product, version=version,
                                                       known_cves=json.dumps(list(cves)))]))
        db.commit()


def store(engine, *notes):
    with Session(engine) as db:
        for note in notes:
            certin.store_note(db, note, NOW)
        db.commit()


def alerts_of(engine, org_id=None):
    with Session(engine) as db:
        query = select(Alert).where(Alert.kind == "certin")
        if org_id is not None:
            query = query.where(Alert.org_id == org_id)
        return [(a.org_id, a.cve_id, json.loads(a.detail), a.title) for a in db.scalars(query.order_by(Alert.id))]


def make_alerts(engine, now=NOW):
    with Session(engine) as db:
        created = certin.create_alerts(db, now)
        db.commit()
        return len(created)


def tags(engine, org_id):
    with Session(engine) as db:
        return certin.tags(db, org_id)


# ---------- the parser (real pages) ----------
def test_parse_year_list_from_the_real_page():
    notes = certin.parse_list(page("list_2026.html"))
    assert len(notes) == 20
    assert notes[0] == {"civn_id": "CIVN-2026-0613", "date": "2026-12-16", "title": "Path Traversal Vulnerability in Python fastcore"}
    assert all(n["date"].startswith("2026-12") and n["title"] for n in notes)


def test_parse_real_note_with_cve_severity_versions_and_fix():
    note = parsed("CIVN-2026-0612")
    assert note["title"] == "Remote Code Injection Vulnerability in Cisco Secure Email Gateway"
    assert note["date"] == "2026-12-16" and note["severity"] == "CRITICAL" and note["cves"] == [CISCO_CVE]
    assert "prior to 3.13.3-118" in note["affected"][0]
    assert note["overview"].startswith("A vulnerability has been reported in Cisco Secure Email Gateway")
    assert note["solution_url"].startswith("https://sec.cloudapps.cisco.com/")
    assert note["url"].endswith("VLCODE=CIVN-2026-0612")
    assert certin.fix_words(note) == "Apply the vendor's security update."


def test_parse_wrong_page_gives_nothing():
    assert certin.parse_note("<html><body>The requested URL is not found.</body></html>", "CIVN-2026-0001") is None
    assert certin.parse_list("<html><body>Site under maintenance</body></html>") == []


@pytest.mark.parametrize("line, rule", [
    ("Cisco Secure Email Gateway running Anti-Spam engine versions prior to 3.13.3-118", ("before", "3.13.3-118")),
    ("Apache Submarine: All versions", ("all",)),
    ("TallyPrime versions 4.0 to 4.1", ("range", "4.0", "4.1")),
    ("Foo Server 2.3 and earlier", ("upto", "2.3")),
    ("Bar app (Android)", None),
])
def test_version_rules(line, rule):
    assert certin.version_rule(line) == rule


def test_version_inside():
    assert certin.version_inside(("before", "3.13.3-118"), "3.13.2") is True
    assert certin.version_inside(("before", "3.13.3-118"), "3.13.3-118") is False
    assert certin.version_inside(("range", "4.0", "4.1"), "4.1") is True
    assert certin.version_inside(("before", "5.1"), "") is None
    assert certin.version_inside(None, "1.0") is None


# ---------- the nightly fetch ----------
def test_first_run_takes_the_last_90_days_only_politely(stored_db, monkeypatch):
    asked, pauses = fake_site(monkeypatch, default=numbered_site)
    with Session(stored_db) as db:
        new = certin.fetch_new(db, NOW)
        db.commit()
        dates = sorted(db.scalars(select(CertInNote.issued)))
    assert asked[0].endswith("pageid=VLNLIST02&year=2026")
    assert new[0] == "CIVN-2026-0613" and len(new) == len(set(new))
    assert dates[0] >= "2026-09-18"   # 90 days before 17 Dec
    assert all(p >= 1 for p in pauses) and len(pauses) >= len(asked) - 1   # a pause before every request


def test_second_night_fetches_only_new_notes(stored_db, monkeypatch):
    fake_site(monkeypatch, default=numbered_site)
    with Session(stored_db) as db:
        first = certin.fetch_new(db, NOW, max_notes=10)
        db.commit()
    asked, _ = fake_site(monkeypatch, default=numbered_site)
    with Session(stored_db) as db:
        second = certin.fetch_new(db, NOW, max_notes=10)
        db.commit()
    assert set(first).isdisjoint(second)   # the cap leaves the rest for the next night, nothing twice
    assert not any(civn in url for url in asked for civn in first)


def test_cap_per_run(stored_db, monkeypatch):
    asked, _ = fake_site(monkeypatch, default=numbered_site)
    with Session(stored_db) as db:
        assert len(certin.fetch_new(db, NOW, max_notes=7)) == 7
    assert len(asked) == 8   # the list + 7 notes


# ---------- cases 1-15 ----------
def test_case01_cve_match_gives_alert_tag_and_priority(stored_db):
    add(stored_db, 2, "MAIL", "Cisco Secure Email Gateway", "3.13.2", cves=[CISCO_CVE])
    add(stored_db, 2, "WEB", "Some web app", "1.0", tier="critical")
    store(stored_db, parsed("CIVN-2026-0612"))
    assert make_alerts(stored_db) == 1
    [(org, civn, detail, title)] = alerts_of(stored_db)
    assert (org, civn) == (2, "CIVN-2026-0612")
    assert title == ("🇮🇳 CERT-In warning (CRITICAL): MAIL system — Remote Code Injection Vulnerability in Cisco Secure "
                     "Email Gateway. Apply the vendor's security update.")
    [tag] = tags(stored_db, 2)["MAIL"]
    assert tag["severity"] == "CRITICAL" and tag["label"] == "affected" and tag["url"].endswith("CIVN-2026-0612")
    with Session(stored_db) as db:
        assert certin.priority_ids(db, 2) == {"MAIL"}
    [shown] = [a for a in plain_alerts(2) if a["kind"] == "certin"]
    assert shown["urgency"] == "Urgent" or shown["date"] < "2026-11-17"


def test_case02_indian_software_without_cve_is_a_possible_name_match(stored_db):
    add(stored_db, 2, "ACCOUNTS", "TallyPrime", "", vendor="Tally Solutions")
    store(stored_db, tally_note())
    [tag] = tags(stored_db, 2)["ACCOUNTS"]
    assert tag["label"] == "possible" and tag["severity"] == "HIGH"
    assert make_alerts(stored_db) == 0   # possible: never "Act today"


def test_case02b_indian_software_with_an_affected_version_is_a_sure_match(stored_db):
    add(stored_db, 2, "ACCOUNTS", "TallyPrime", "4.1", vendor="Tally Solutions")
    store(stored_db, tally_note())
    assert tags(stored_db, 2)["ACCOUNTS"][0]["label"] == "affected"
    assert make_alerts(stored_db) == 1


def test_case03_user_already_on_a_fixed_version_gets_nothing(stored_db):
    add(stored_db, 2, "ACCOUNTS", "TallyPrime", "5.1", vendor="Tally Solutions")
    add(stored_db, 2, "MAILGW", "Cisco Secure Email Gateway", "3.13.3-118", vendor="Cisco")
    store(stored_db, tally_note(), {**parsed("CIVN-2026-0612"), "cves": []})   # name + version only
    assert tags(stored_db, 2) == {}
    assert make_alerts(stored_db) == 0


def test_case04_unknown_version_is_possible_no_alert_but_in_details(stored_db):
    add(stored_db, 2, "ACCOUNTS", "TallyPrime", "", vendor="Tally Solutions")
    store(stored_db, tally_note())
    assert make_alerts(stored_db) == 0
    from app.inventory.editing import list_inventory
    with Session(stored_db) as db:
        [row] = list_inventory(db, 2)
    assert row["certin"][0]["label"] == "possible" and row["certin"][0]["civn_id"] == "CIVN-2026-0590"


def test_case05_same_note_two_nights_no_duplicate(stored_db):
    add(stored_db, 2, "MAIL", "Cisco Secure Email Gateway", "3.13.2", cves=[CISCO_CVE])
    store(stored_db, parsed("CIVN-2026-0612"))
    assert make_alerts(stored_db) == 1
    store(stored_db, parsed("CIVN-2026-0612"))   # seen again the next night
    assert make_alerts(stored_db, datetime(2026, 12, 18, 3, 15, tzinfo=timezone.utc)) == 0
    assert len(alerts_of(stored_db)) == 1


def test_case06_one_note_several_systems_one_alert_listing_all(stored_db):
    add(stored_db, 2, "MAIL-A", "Cisco Secure Email Gateway", "3.13.2", cves=[CISCO_CVE])
    add(stored_db, 2, "MAIL-B", "Cisco Secure Email Gateway", "3.12", cves=[CISCO_CVE])
    store(stored_db, parsed("CIVN-2026-0612"))
    assert make_alerts(stored_db) == 1
    [(_, _, detail, title)] = alerts_of(stored_db)
    assert [a["id"] for a in detail["assets"]] == ["MAIL-A", "MAIL-B"]
    assert "MAIL-A system, MAIL-B system" in title
    add(stored_db, 2, "MAIL-C", "Cisco Secure Email Gateway", "3.11", cves=[CISCO_CVE])   # a third one later: same alert
    assert make_alerts(stored_db) == 0
    [(_, _, detail, title)] = alerts_of(stored_db)
    assert len(detail["assets"]) == 3 and "MAIL-C system" in title


def test_case07_site_down_keeps_old_data_records_failure_app_fine(stored_db, monkeypatch):
    store(stored_db, parsed("CIVN-2026-0612"))
    with Session(stored_db) as db:
        certin.record_status(db, None, NOW)
        db.commit()
    fake_site(monkeypatch, down=True)
    result = certin.run(datetime(2026, 12, 18, 3, 15, tzinfo=timezone.utc))
    assert result["new"] == [] and "could not be reached" in result["errors"][0]
    with Session(stored_db) as db:
        assert db.get(CertInNote, "CIVN-2026-0612") is not None   # old data kept
        row = db.get(FeedStatus, "certin")
        assert row.status == "failed" and row.last_success_at.startswith("2026-12-17")
        info = certin.status(db)
    assert certin.status_line(info) == "CERT-In check not updated since 2026-12-17"
    from app.services import refresh   # the nightly job carries on: other steps still run
    monkeypatch.setattr(refresh, "STEPS", [("certin", refresh.step_certin), ("after", lambda: [])])
    job = refresh.run_refresh_job("test")
    with Session(stored_db) as db:
        from app.db.models import Job
        finished = db.get(Job, job)
        assert finished.status == "partial" and json.loads(finished.detail) == {"certin": "1 problem(s)", "after": "ok"}


def test_case08_layout_changed_is_a_failure_not_no_new_notes(stored_db, monkeypatch):
    fake_site(monkeypatch, pages={certin.LIST_URL.format(year=2026): "<html><body><p>New look!</p></body></html>"})
    result = certin.run(NOW)
    assert result["errors"] and "had no notes" in result["errors"][0]
    with Session(stored_db) as db:
        assert db.get(FeedStatus, "certin").status == "failed"
    # the list still parses but no note does
    fake_site(monkeypatch, pages={certin.LIST_URL.format(year=2026): page("list_2026.html")},
              default=lambda url: "<html><body><table><tr><td>redesigned</td></tr></table></body></html>")
    result = certin.run(NOW)
    assert result["errors"] and "could be read" in result["errors"][0]


def test_case09_old_note_no_alert_tag_stays(stored_db):
    add(stored_db, 2, "MAIL", "Cisco Secure Email Gateway", "3.13.2", cves=[CISCO_CVE])
    store(stored_db, {**parsed("CIVN-2026-0612"), "date": "2026-10-01"})
    assert make_alerts(stored_db) == 0
    assert tags(stored_db, 2)["MAIL"][0]["civn_id"] == "CIVN-2026-0612"


@pytest.mark.parametrize("severity", ["LOW", "MEDIUM"])
def test_case10_low_or_medium_is_a_tag_only(stored_db, severity):
    add(stored_db, 2, "MAIL", "Cisco Secure Email Gateway", "3.13.2", cves=[CISCO_CVE])
    store(stored_db, {**parsed("CIVN-2026-0612"), "severity": severity})
    assert make_alerts(stored_db) == 0
    assert tags(stored_db, 2)["MAIL"][0]["severity"] == severity
    with Session(stored_db) as db:
        assert certin.priority_ids(db, 2) == set()


def test_case11_january_reads_the_previous_year_too(stored_db, monkeypatch):
    january = datetime(2027, 1, 5, 3, 15, tzinfo=timezone.utc)
    assert certin.years_to_read(january.date()) == [2027, 2026]
    assert certin.years_to_read(NOW.date()) == [2026]
    new_year = ('<table><tr><td><li><a href="x"><span>CERT-In Vulnerability Note CIVN-2027-0002</span></a></li></td></tr>'
                '<tr><td><span> &nbsp;(January 4, 2027) </span></td></tr><tr><td><div>Flaw in Foo</div></td></tr></table>')
    pages = {certin.LIST_URL.format(year=2027): new_year, certin.LIST_URL.format(year=2026): page("list_2026.html")}

    def site(url):
        if "CIVN-2027-" in url:
            return note_page(url.split("VLCODE=")[1], "January 04, 2027")
        return numbered_site(url)
    asked, _ = fake_site(monkeypatch, pages=pages, default=site)
    with Session(stored_db) as db:
        new = certin.fetch_new(db, january, max_notes=12)
    assert any("year=2027" in url for url in asked) and any("year=2026" in url for url in asked)
    assert new[:2] == ["CIVN-2027-0002", "CIVN-2027-0001"]
    assert any(civn.startswith("CIVN-2026-") for civn in new)   # late-December notes of the old year


def test_case12_encoding_nbsp_and_odd_characters():
    note = tally_note()
    assert note["title"] == "Multiple Vulnerabilities in Tally Solutions TallyPrime © édition"
    assert note["affected"] == ["TallyPrime versions prior to 5.1"] and note["date"] == "2026-12-01"
    assert "\xa0" not in json.dumps(note, ensure_ascii=False)


def test_case12b_latin1_bytes_from_the_site_decode_cleanly(monkeypatch):
    fake_site(monkeypatch, pages={"https://example.test/u": "Caf\xe9&nbsp;\xa9 2026"})
    assert certin.clean(certin.get("https://example.test/u")) == "Café © 2026"


def test_case13_alerts_and_tags_only_for_the_owning_org(stored_db):
    add(stored_db, 2, "MAIL", "Cisco Secure Email Gateway", "3.13.2", cves=[CISCO_CVE])
    add(stored_db, 3, "OTHER", "NGINX", "1.25.3")
    store(stored_db, parsed("CIVN-2026-0612"))
    make_alerts(stored_db)
    assert [org for org, *_ in alerts_of(stored_db)] == [2]
    assert tags(stored_db, 3) == {} and tags(stored_db, 1).get("MAIL") is None
    assert [a for a in plain_alerts(3) if a["kind"] == "certin"] == []


def test_case14_system_added_after_the_nightly_run_matches_at_once(stored_db, monkeypatch):
    store(stored_db, parsed("CIVN-2026-0612"))
    asked, _ = fake_site(monkeypatch)
    add(stored_db, 2, "MAIL", "Cisco Secure Email Gateway", "3.13.2", cves=[CISCO_CVE])
    from app.services import assessment
    with Session(stored_db) as db:
        assessment.record_certin_alerts(db)   # what every add / import / edit runs
    assert asked == []   # no download
    assert [civn for _, civn, *_ in alerts_of(stored_db, 2)] == ["CIVN-2026-0612"]
    assert tags(stored_db, 2)["MAIL"]


def test_case15_empty_account_shows_nothing_without_errors(empty_db):
    with Session(empty_db) as db:
        assert certin.tags(db, 1) == {} and certin.priority_ids(db, 1) == set() and certin.create_alerts(db, NOW) == []
        assert certin.status_line(certin.status(db)) == "CERT-In (Govt. of India) vulnerability notes: not checked yet"
    store(empty_db, parsed("CIVN-2026-0612"))
    with Session(empty_db) as db:
        assert certin.tags(db, 1) == {} and certin.create_alerts(db, NOW) == []


# ---------- what CERT-In must not change ----------
def test_certin_never_changes_the_rupee_figures(stored_db):
    from app.services import assessment
    with Session(stored_db) as db:
        before = {a.id: a.ale for a in db.scalars(select(Asset))}
    store(stored_db, parsed("CIVN-2026-0612"), parsed("CIVN-2026-0600"), tally_note())
    with Session(stored_db) as db:
        assessment.recalculate_risk(db)
        assert {a.id: a.ale for a in db.scalars(select(Asset))} == before


def test_name_alone_on_a_cve_note_never_matches(stored_db):
    """A note WITH CVEs about non-Indian software is matched by CVE only (NVD already covers the versions)."""
    add(stored_db, 2, "MAILGW", "Cisco Secure Email Gateway", "3.13.2", vendor="Cisco")
    store(stored_db, parsed("CIVN-2026-0612"))
    assert tags(stored_db, 2) == {}


# ---------- priority ----------
ATTACKED = {"status": "problems", "kev": 1}
UPDATE = {"status": "problems", "software": [{"epss_max": 0.02}]}
EOL = {"status": "out_of_support"}
CANT = {"status": "cant_check"}


def order(rows):
    return [name for name, *_ in sorted(rows, key=lambda r: priority.sort_key(r[1], r[2], r[0], 0.0, *r[3:]))]


def test_owner_rule_high_attacked_above_critical_update():
    """Owner-approved rule (kept): a High system that is Attacked now ranks above a Critical one that only needs an update."""
    assert order([("crit-update", "critical", UPDATE), ("high-attacked", "high", ATTACKED)]) == ["high-attacked", "crit-update"]


def test_certin_ranks_just_after_attacked_now_in_its_group():
    rows = [("eol", "high", EOL), ("att", "high", ATTACKED), ("cert", "high", UPDATE, True), ("upd", "critical", UPDATE)]
    assert order(rows) == ["att", "cert", "eol", "upd"]
    # never above a more important group's problem rules: a Medium CERT-In system stays below High problems
    assert order([("med-cert", "medium", UPDATE, True), ("high-upd", "high", UPDATE)]) == ["high-upd", "med-cert"]
    # a system CRQ can't check (Tally) with a sure CERT-In warning still counts as a problem
    assert order([("tally", "high", CANT, True), ("eol", "high", EOL)]) == ["tally", "eol"]


def test_parse_real_note_with_systems_affected_heading_indian_app():
    """Real page: an Indian app (Tata Motors iRA) under "Systems Affected", "26.7.3 and below"."""
    note = parsed("CIVN-2026-0537")
    assert note["severity"] == "HIGH" and note["affected"][0] == "Tata Motors iRA 2.0 versions 26.7.3 and below"
    assert certin.version_rule(note["affected"][0]) == ("upto", "26.7.3")
    assert note["cves"]


def test_fix_words_hide_the_raw_link_text():
    note = {"solution": "Users are advised to apply appropriate updates as mentioned: https://www.jetbrains.com/x"}
    assert certin.fix_words(note) == "Apply the vendor's security update."
    assert certin.fix_words({"solution": "Upgrade TallyPrime to release 5.1. Then restart."}) == "Upgrade TallyPrime to release 5.1."
    assert certin.fix_words({"solution": ""}) == "See the official CERT-In note for the fix."
