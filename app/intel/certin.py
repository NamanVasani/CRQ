"""CERT-In (Indian Computer Emergency Response Team, Govt. of India) vulnerability notes: fetch, parse, match.

CERT-In has no API and no RSS feed, only old-style HTML pages (ISO-8859-1):
- the year list  s2cMainServlet?pageid=VLNLIST02&year=2026  shows the newest notes (CIVN-2026-0613 …) with a date and title;
- each note     s2cMainServlet?pageid=PUBVLNOTES01&VLCODE=CIVN-2026-0612  has the severity, the affected software,
  an overview, the solution and the CVE IDs.
The list's "Next" link does not work for a program, but note numbers count up through the year. So each night CRQ
reads the year list for the newest number, then walks the numbers downwards and downloads ONLY the notes it has not
stored yet, until it reaches notes older than WINDOW_DAYS (the first run therefore takes the last 90 days), with a
pause between requests and at most MAX_NOTES_PER_RUN notes per night. In January the previous year's list is read too.

Safe failure: when the site is down, or its layout changed so nothing parses, the stored notes are kept, the failure
is written to feed_status ("certin") and the nightly job carries on. A note list that parses to 0 notes while the site
answered is a failure, never "no new notes".

Matching a note to a system (matches()):
1. CVE IDs: a CVE on the system (an affected / possibly affected finding, or typed in by hand) is in the note
   → "affected"; a finding whose version is unknown → "possible".
2. Product name, only for notes without CVEs or about Indian software (Tally, Busy, banks, UPI apps…): the system's
   catalog vendor / product name must appear in the note's "Software Affected" text. When a version rule can be read
   ("prior to X", "X to Y", "X and earlier", "all versions") and the system's version is known, it decides:
   inside → "affected", outside → no match (already fixed). Otherwise the match is only "possible".
CERT-In never changes the ₹ figures (NVD and CISA KEV already count those weaknesses); it only affects priority,
alerts and labels.
"""
import html
import json
import logging
import re
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

from sqlalchemy import select

from app.config import LOGGER_NAME
from app.wording import plain_day

log = logging.getLogger(LOGGER_NAME)

SOURCE = "certin"
BASE_URL = "https://www.cert-in.org.in/s2cMainServlet"
LIST_URL = BASE_URL + "?pageid=VLNLIST02&year={year}"
NOTE_URL = BASE_URL + "?pageid=PUBVLNOTES01&VLCODE={civn}"
# polite and honest: says what CRQ is, no personal name or e-mail
USER_AGENT = "CRQ-vulnerability-check/1.0 (cyber risk app for small businesses; polite nightly fetch)"
DELAY_SECONDS = 1.5
TIMEOUT_SECONDS = 30
MAX_NOTES_PER_RUN = 150
MAX_MISSES_IN_A_ROW = 5   # a few unreadable / missing notes in a row: stop walking down (never loop to note 1)
WINDOW_DAYS = 90
ACT_TODAY_DAYS = 30
URGENT_SEVERITIES = ("CRITICAL", "HIGH")
SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}

urlopen = urllib.request.urlopen   # replaced in tests: nothing reaches the internet
sleep = time.sleep

CIVN_RE = re.compile(r"CIVN-(\d{4})-(\d{3,5})")
CVE_RE = re.compile(r"CVE-\d{4}-\d{4,}")
DATE_RE = re.compile(r"([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})")
AFFECTED_HEADINGS = ("Software Affected", "Systems Affected", "Products Affected", "Affected Software", "Affected Products",
                     "Affected Systems", "Systems / Software Affected", "Software/Systems Affected")
HEADINGS = AFFECTED_HEADINGS + ("Overview", "Target Audience", "Risk Assessment", "Impact Assessment", "Description",
            "Solution", "Vendor Information", "References", "CVE Name", "Disclaimer", "Workaround")


class CertInError(Exception):
    """The site could not be read, or its pages no longer parse."""


# ---------- reading the pages ----------
def get(url):
    """The page as text. ISO-8859-1 is the site's encoding (every byte decodes, so odd characters never crash)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as answer:
            raw = answer.read()
            charset = answer.headers.get_content_charset() if getattr(answer, "headers", None) else None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise CertInError(f"CERT-In could not be reached: {exc}") from exc
    try:
        return raw.decode(charset or "iso-8859-1")
    except (LookupError, UnicodeDecodeError):
        return raw.decode("iso-8859-1")


def clean(text):
    """Plain text: entities decoded, &nbsp; and odd spaces made normal spaces, runs of spaces made one."""
    text = html.unescape(text or "").replace("\xa0", " ").replace("​", "").replace("\r", "")
    return re.sub(r"[ \t\f\v]+", " ", text).strip()


def to_lines(page):
    """The page's visible text, one block per line (tags that end a block become line breaks)."""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    page = re.sub(r"(?i)<br\s*/?>|</(p|li|tr|td|div|h\d|ul|span|table|font)>", "\n", page)
    page = re.sub(r"(?i)<li\b[^>]*>", "\n", page)
    page = re.sub(r"<[^>]+>", " ", page)
    return [line for line in (clean(part) for part in page.split("\n")) if line]


def parse_date(text):
    found = DATE_RE.search(text or "")
    if not found:
        return ""
    try:
        return datetime.strptime(f"{found.group(1)} {found.group(2)} {found.group(3)}", "%B %d %Y").date().isoformat()
    except ValueError:
        return ""


def parse_list(page):
    """[{"civn_id", "date", "title"}] from a year list page, newest first."""
    lines = to_lines(page)
    notes = []
    for index, line in enumerate(lines):
        found = re.fullmatch(r"CERT-In Vulnerability Note\s+(CIVN-\d{4}-\d{3,5})", line)
        if not found:
            continue
        rest = lines[index + 1:index + 3]
        notes.append({"civn_id": found.group(1), "date": parse_date(rest[0]) if rest else "",
                      "title": rest[1] if len(rest) > 1 and not rest[1].startswith("CERT-In") else ""})
    return notes


def _section(lines, heading):
    """The lines after a heading, up to the next heading."""
    for index, line in enumerate(lines):
        if line.rstrip(" :") == heading:
            out = []
            for following in lines[index + 1:]:
                if following.rstrip(" :") in HEADINGS:
                    break
                out.append(following)
            return out
    return []


def parse_note(page, civn_id):
    """One note as a dict, or None when the page has no note in it (wrong layout, error page)."""
    lines = to_lines(page)
    start = next((i for i, line in enumerate(lines) if civn_id in line), None)
    if start is None:
        return None
    lines = lines[start:]
    severity = next((m.group(1).upper() for line in lines
                     for m in [re.search(r"Severity Rating\s*:\s*([A-Za-z]+)", line)] if m), "")
    issued = next((parse_date(line) for line in lines if line.startswith("Original Issue Date")), "")
    title = next((line for line in lines[1:6] if not line.startswith(("Original Issue", "Severity", "CERT-In"))), "")
    if not title or not (severity or issued):
        return None
    affected = next((found for heading in AFFECTED_HEADINGS if (found := _section(lines, heading))), [])
    overview = " ".join(_section(lines, "Overview"))
    solution_lines = _section(lines, "Solution")
    solution = " ".join(solution_lines)
    links = [word for line in solution_lines for word in line.split() if word.startswith("http")]
    cves = sorted(set(CVE_RE.findall("\n".join(_section(lines, "CVE Name")))) or set(CVE_RE.findall("\n".join(lines))))
    return {"civn_id": civn_id, "date": issued, "title": title[:300], "severity": severity or "UNKNOWN",
            "affected": [line[:500] for line in affected][:40], "cves": cves, "overview": overview[:600],
            "solution": solution[:1000], "solution_url": links[0] if links else "", "url": NOTE_URL.format(civn=civn_id)}


def fix_words(note):
    """A short fix for alerts: "Apply the vendor's security update (link)", or the start of the solution text."""
    solution = (note.get("solution") or "").strip()
    if not solution:
        return "See the official CERT-In note for the fix."
    lower = solution.lower()
    if solution.startswith("http") or "appropriate update" in lower or "appropriate security update" in lower \
            or "updates as mentioned" in lower:
        return "Apply the vendor's security update."
    words = solution.split(". ")[0]
    return (words[:157] + "…") if len(words) > 160 else words.rstrip(".") + "."


# ---------- the nightly fetch ----------
def _number(civn_id):
    found = CIVN_RE.fullmatch(civn_id)
    return (int(found.group(1)), int(found.group(2))) if found else (0, 0)


def years_to_read(today):
    """This year's list, and in January the previous year's too (late-December notes)."""
    return [today.year, today.year - 1] if today.month == 1 else [today.year]


def fetch_new(db, now=None, max_notes=MAX_NOTES_PER_RUN, delay=DELAY_SECONDS):
    """Download the notes not stored yet (last WINDOW_DAYS days) and store them. Returns the new CIVN IDs.
    Raises CertInError when the site is down or nothing parses (the caller records the failure)."""
    from app.db.models import CertInNote
    now = now or datetime.now(timezone.utc)
    cutoff = (now.date() - timedelta(days=WINDOW_DAYS)).isoformat()
    stored = {row.civn_id: row.issued for row in db.scalars(select(CertInNote))}
    new, fetched, failed_parses = [], 0, 0
    first = True
    for year in years_to_read(now.date()):
        if not first:
            sleep(delay)
        first = False
        listing = [row for row in parse_list(get(LIST_URL.format(year=year))) if row["civn_id"].startswith(f"CIVN-{year}-")]
        if not listing:
            raise CertInError(f"the CERT-In list for {year} had no notes in it (the page layout may have changed)")
        listed = {row["civn_id"]: row for row in listing}
        top = max(_number(row["civn_id"])[1] for row in listing)
        misses = 0
        for number in range(top, 0, -1):
            civn = f"CIVN-{year}-{number:04d}"
            known_date = stored.get(civn) or listed.get(civn, {}).get("date")
            if known_date and known_date < cutoff:
                break   # older than the window: everything below is older too
            if civn in stored:
                continue
            if fetched >= max_notes:
                break
            sleep(delay)
            fetched += 1
            note = parse_note(get(NOTE_URL.format(civn=civn)), civn)
            if note is None:
                failed_parses += 1
                misses += 1
                if misses >= MAX_MISSES_IN_A_ROW:
                    break
                continue
            misses = 0
            if note["date"] and note["date"] < cutoff:
                break
            store_note(db, note, now)
            db.commit()   # C4: saved note by note; nothing stays locked while the next page is downloaded (this takes minutes)
            stored[civn] = note["date"]
            new.append(civn)
    if fetched and not new and failed_parses == fetched:
        raise CertInError(f"none of the {fetched} CERT-In notes could be read (the page layout may have changed)")
    return new


def store_note(db, note, now):
    from app.db.models import CertInNote
    row = db.get(CertInNote, note["civn_id"]) or CertInNote(civn_id=note["civn_id"])
    row.issued, row.title, row.severity = note["date"], note["title"], note["severity"]
    row.affected, row.cves = json.dumps(note["affected"], ensure_ascii=False), json.dumps(note["cves"])
    row.overview, row.solution, row.solution_url = note["overview"], note["solution"], note["solution_url"]
    row.url, row.fetched_at = note["url"], now.isoformat(timespec="seconds")
    db.add(row)


def record_status(db, error, now):
    from app.db.models import FeedStatus
    row = db.get(FeedStatus, SOURCE) or FeedStatus(source=SOURCE)
    stamp = now.isoformat(timespec="seconds")
    row.attempted_at = stamp
    if error:
        row.status, row.error = "failed", str(error)[:2000]
    else:
        row.status, row.last_success_at, row.error = "ok", stamp, None
    db.add(row)


def run(now=None, **options):
    """The refresh step: fetch, store, record the result, then make the alerts. Never raises.
    Returns {"new": [...], "alerts": n, "errors": [...]}."""
    from sqlalchemy.orm import Session

    from app.services.alerts import _engine
    now = now or datetime.now(timezone.utc)
    errors, new = [], []
    with Session(_engine()) as db:
        try:
            new = fetch_new(db, now, **options)
            db.commit()
        except Exception as exc:   # down, timed out, layout changed: keep the old notes, say so, carry on
            db.rollback()
            log.warning("CERT-In fetch failed: %s", exc)
            errors.append(f"CERT-In: {exc}")
        record_status(db, errors[0] if errors else None, now)
        db.commit()
        created = 0
        try:
            created = len(create_alerts(db, now))
            db.commit()
        except Exception as exc:
            db.rollback()
            log.exception("CERT-In alerts failed")
            errors.append(f"CERT-In alerts: {exc}")
    log.info("CERT-In: %d new note(s), %d alert(s)", len(new), created)
    return {"new": new, "alerts": created, "errors": errors}


def status(db):
    """{"last_success": date or None, "failed": bool, "notes": n} for How we calculate and Reports."""
    from sqlalchemy import func

    from app.db.models import CertInNote, FeedStatus
    row = db.get(FeedStatus, SOURCE)
    count = db.scalar(select(func.count()).select_from(CertInNote)) or 0
    last = (row.last_success_at or "")[:10] if row else ""
    return {"last_success": last or None, "failed": bool(row and row.status == "failed"), "notes": count,
            "attempted": (row.attempted_at or "")[:10] if row else None}


def status_line(info):
    """The one line for Reports / How we calculate."""
    if info["failed"]:
        return f"CERT-In check not updated since {info['last_success'] or 'never'}"
    if info["last_success"]:
        return f"Also checked against the warnings of CERT-In, the Indian government's cyber security agency. Last updated {plain_day(info['last_success'])}."
    return "CERT-In (Govt. of India) vulnerability notes: not checked yet"


# ---------- matching ----------
INDIAN_WORDS = ("tally", "busy", "marg", "npci", "upi", "bhim", "rupay", "aadhaar", "digilocker", "umang", "gstn", "gst ",
                "state bank", "sbi", "hdfc", "icici", "axis bank", "kotak", "paytm", "phonepe", "mobikwik", "razorpay",
                "zoho", "cowin", "irctc", "c-dac", "cdac", "nic ", "india")
GENERIC = {"server", "office", "windows", "client", "app", "agent", "portal", "gateway", "database", "router",
           "firewall", "browser", "mail", "email", "web", "cloud", "mobile", "desktop", "suite", "studio", "manager"}


@lru_cache(maxsize=50_000)   # the same note titles and program names are compared on every screen
def norm(text):
    return " " + " ".join(re.findall(r"[a-z0-9]+", (text or "").lower())) + " "


def is_indian(note):
    return _has_indian_word(note["title"] + " " + " ".join(note["affected"]))


@lru_cache(maxsize=10_000)   # the answer depends on the text only
def _has_indian_word(text):
    text = norm(text)
    return any(norm(word) in text for word in INDIAN_WORDS)


def version_key(text):
    numbers = re.findall(r"\d+", text or "")
    return tuple(int(n) for n in numbers[:6]) if numbers else None


def version_rule(line):
    """("before", X) | ("upto", X) | ("range", X, Y) | ("all",) | None from a "Software Affected" line."""
    text = line.lower()
    if re.search(r"\ball (supported )?versions\b", text):
        return ("all",)
    v = r"v?(\d+(?:[.\-_]\d+)*[a-z0-9.\-]*)"
    found = re.search(rf"(?:prior to|before|earlier than|below|lower than|older than|<)\s*(?:version\s*)?{v}", text)
    if found:
        return ("before", found.group(1))
    found = re.search(rf"{v}\s*(?:and|or)\s*(?:prior|earlier|below|older)", text)
    if found:
        return ("upto", found.group(1))
    found = re.search(rf"(?:versions?\s*)?{v}\s*(?:to|through|till|upto|up to|-|–)\s*(?:version\s*)?{v}", text)
    if found and version_key(found.group(1)) and version_key(found.group(2)):
        return ("range", found.group(1), found.group(2))
    return None


def version_inside(rule, version):
    """True / False when the rule decides it, None when it can't (unknown version or unreadable rule)."""
    if rule is None:
        return None
    if rule[0] == "all":
        return True
    mine = version_key(version)
    if mine is None:
        return None
    if rule[0] == "before":
        return mine < version_key(rule[1])
    if rule[0] == "upto":
        return mine <= version_key(rule[1])
    low, high = version_key(rule[1]), version_key(rule[2])
    return low <= mine <= high


def name_phrases(software):
    """The names a note may use for a program: the catalog product (and vendor + product)."""
    from app.intel.names import match as catalog_match
    vendor, product = software.vendor or "", software.product or ""
    found = catalog_match(vendor, product)
    if found:
        vendor, product = found.vendor or vendor, found.product or product
    phrases = []
    product_n, vendor_n = norm(product).strip(), norm(vendor).strip()
    if product_n:
        single_generic = " " not in product_n and (len(product_n) < 5 or product_n in GENERIC)
        phrases.append((product_n, vendor_n if single_generic and vendor_n and vendor_n != product_n else ""))
    return phrases


def product_match(note, software):
    """None (no match) or "affected" / "possible" for one program and one note, from names and versions."""
    for phrase, needs_vendor in name_phrases(software):
        for line in note["affected"] or [note["title"]]:
            text = norm(line)
            if f" {phrase} " not in text or (needs_vendor and f" {needs_vendor} " not in text):
                continue
            inside = version_inside(version_rule(line), software.version)
            if inside is False:
                continue   # the user is already on a fixed version
            return "affected" if inside else "possible"
    return None


def note_dict(row):
    return {"civn_id": row.civn_id, "date": row.issued, "title": row.title, "severity": row.severity,
            "affected": json.loads(row.affected or "[]"), "cves": json.loads(row.cves or "[]"),
            "overview": row.overview, "solution": row.solution, "solution_url": row.solution_url, "url": row.url}


_notes_memo = {}


def stored_notes(db):
    """Every stored note (as dicts), read once per change of the table."""
    from sqlalchemy import func

    from app.db.models import CertInNote
    key = (id(db.get_bind()), db.scalar(select(func.count()).select_from(CertInNote)),
           db.scalar(select(func.max(CertInNote.fetched_at))))
    if key not in _notes_memo:
        _notes_memo.clear()
        _notes_memo[key] = [note_dict(row) for row in db.scalars(select(CertInNote).order_by(CertInNote.civn_id.desc()))]
    return _notes_memo[key]


def asset_matches(asset, notes):
    """[{note fields…, "label": "affected"|"possible", "how": "cve"|"name", "software": [...]}] for one system."""
    from app.db.models import asset_cve_labels
    from app.intel.versions import UNKNOWN
    labels = {cve: "affected" for cve, label in asset_cve_labels(asset).items()}
    for finding in asset.findings:
        if finding.label == UNKNOWN:
            labels.setdefault(finding.cve_id, "possible")
    out = []
    for note in notes:
        hits = {cve: labels[cve] for cve in note["cves"] if cve in labels}
        if hits:
            names = sorted({" ".join(p for p in (s.product, s.version) if p) for s in asset.software
                            if any(f.software_id == s.id and f.cve_id in hits for f in asset.findings)
                            or set(s.cve_list) & set(hits)})
            label = "affected" if "affected" in hits.values() else "possible"
            out.append({**note, "label": label, "how": "cve", "software": names})
            continue
        if note["cves"] and not is_indian(note):
            continue
        found = {}
        for software in asset.software:
            label = product_match(note, software)
            if label:
                found[" ".join(p for p in (software.product, software.version) if p)] = label
        if found:
            out.append({**note, "label": "affected" if "affected" in found.values() else "possible", "how": "name",
                        "software": sorted(found)})
    out.sort(key=lambda n: (n["label"] != "affected", SEVERITY_ORDER.get(n["severity"], 9), n["date"] and -int(n["date"].replace("-", ""))))
    return out


def is_recent(note, today=None, days=ACT_TODAY_DAYS):
    today = today or date.today()
    try:
        return (today - date.fromisoformat(note["date"])).days <= days
    except (TypeError, ValueError):
        return False


def acts_today(match, today=None):
    """An "Act today" alert: a sure match, CRITICAL or HIGH, from the last 30 days."""
    return match["label"] == "affected" and match["severity"] in URGENT_SEVERITIES and is_recent(match, today)


def bumps_priority(match):
    """Priority: a sure CRITICAL / HIGH match ranks just after "Attacked now" (whatever its age: still unfixed)."""
    return match["label"] == "affected" and match["severity"] in URGENT_SEVERITIES


def org_matches(db, org_id, assets=None):
    """{asset_id: [matches]} for one organisation's systems only (assets: that org's, when already read)."""
    from app.db.models import Asset
    notes = stored_notes(db)
    if not notes:
        return {}
    result = {}
    for asset in db.scalars(select(Asset).where(Asset.org_id == org_id)).all() if assets is None else assets:
        found = asset_matches(asset, notes)
        if found:
            result[asset.id] = found
    return result


def priority_ids(db, org_id, assets=None):
    """The org's systems with a sure CRITICAL / HIGH CERT-In match."""
    return {asset_id for asset_id, found in org_matches(db, org_id, assets).items() if any(bumps_priority(m) for m in found)}


def tags(db, org_id):
    """{asset_id: [{"civn_id", "title", "severity", "date", "url", "label", "fix"}]} for My Business."""
    return {asset_id: [{key: m[key] for key in ("civn_id", "title", "severity", "date", "url", "label")} | {"fix": fix_words(m)}
                       for m in found] for asset_id, found in org_matches(db, org_id).items()}


KIND = "certin"


def create_alerts(db, now=None, org_ids=None):
    """One alert per organisation per note, listing every matching system; a system that matches later is added to
    the same alert (never a second alert). Only "Act today" matches make alerts. Returns the new Alerts."""
    from sqlalchemy.exc import IntegrityError

    from app.db.models import Alert, Asset
    now = now or datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds") if isinstance(now, datetime) else str(now)
    today = now.date() if isinstance(now, datetime) else date.today()
    if org_ids is None:
        org_ids = sorted(set(db.scalars(select(Asset.org_id))))
    created = []
    for org_id in org_ids:
        by_note = {}
        for asset_id, found in org_matches(db, org_id).items():
            asset = db.get(Asset, asset_id)
            for m in found:
                if acts_today(m, today):
                    entry = by_note.setdefault(m["civn_id"], {"note": m, "assets": []})
                    entry["assets"].append({"id": asset.id, "name": asset.name, "software": m["software"], "label": m["label"]})
        for civn, entry in sorted(by_note.items()):
            note, assets = entry["note"], entry["assets"]
            detail = {"assets": assets, "date_added": note["date"], "severity": note["severity"], "note_title": note["title"],
                      "url": note["url"], "fix": fix_words(note)}
            existing = db.scalars(select(Alert).where(Alert.org_id == org_id, Alert.kind == KIND, Alert.cve_id == civn)).first()
            title = alert_title(note, assets)
            if existing:
                old = json.loads(existing.detail)
                if {a["id"] for a in old.get("assets", [])} != {a["id"] for a in assets}:
                    merged = {a["id"]: a for a in old.get("assets", []) + assets}
                    detail["assets"] = sorted(merged.values(), key=lambda a: a["name"].lower())
                    existing.detail, existing.title = json.dumps(detail, ensure_ascii=False), alert_title(note, detail["assets"])
                continue
            alert = Alert(org_id=org_id, kind=KIND, cve_id=civn, title=title, created_at=stamp,
                          detail=json.dumps(detail, ensure_ascii=False))
            try:
                with db.begin_nested():
                    db.add(alert)
            except IntegrityError:
                continue
            created.append(alert)
    return created


def alert_title(note, assets):
    names = ", ".join(a["name"] for a in assets)
    return f"🇮🇳 CERT-In warning ({note['severity']}): {names} — {note['title']}. {fix_words(note)}"
