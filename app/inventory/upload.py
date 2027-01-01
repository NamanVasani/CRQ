"""CSV-1 (and Excel, app/inventory/excel.py): an upload that never gets stuck, with live progress and a preview before anything is saved.

How it works (plain words):
1. The browser sends the file. CRQ starts a background job and answers at once with a job id.
2. The job reads the file, checks every row and matches each program to CRQ's software list. The browser
   asks for the job's state about twice a second and shows each step ("Checking rows (12/50)…") with a ✓.
3. Nothing is saved yet: the owner sees a preview, one line per system, with problems in plain words. They
   can fix a value, skip a row, and say which program a single "version" column belongs to.
4. "Save N systems" saves the good systems (bad ones never block good ones), loads the saved threat-data copies
   for the new programs (remote NVD look-ups are queued for the background, never waited for) and recalculates
   the risk ONCE at the end.

Forgiving reading: values in any case; yes/no/y/n/true/false; importance low/medium/high/critical; extra program
columns (Server, Web server, Database, OS, Framework, Website / web app) become more software on the same system;
a column that only repeats another is ignored (and said so); no loss amounts → the default size for its
importance, from the business's turnover (app/customer/business.py presets), shown as "default".

Jobs live in memory (one CRQ process), belong to one organisation, and are forgotten after an hour.
"""
import csv
import json
import logging
import re
import secrets
import threading
import time
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import LOGGER_NAME
from app.db.models import Asset
from app.inventory import csv_import, excel
from app.inventory.store import get_or_create_software, new_asset_id, tag_links
from app.inventory.validation import FALSE_WORDS, MAX_TEXT, TIERS, TRUE_WORDS, check_text, parse_amount

log = logging.getLogger(LOGGER_NAME)

STEP_PAUSE = 0.0        # seconds at the start of each step; only tests set it, to photograph each step
ROW_PAUSE = 0.0         # seconds per row while checking; only tests set it
STALL_SECONDS = 120     # a running job with no progress for this long is reported as failed (never a spinner forever)
JOB_TTL = 3600
MAX_JOBS = 200
READ_LIMIT = 60         # seconds for reading and checking one file; then it really stops
MAX_WORKING = 2         # uploads of one business that are being read or saved at the same time
MAX_PROGRAM_COLUMNS = 20
MAX_PREVIEW = 10_000_000   # characters of the whole preview as it is sent to the browser (5,000 normal systems: about 3 million)
MAX_RECENT = 10         # finished uploads that are remembered for one business
MAX_QUOTE = 60          # characters of a value or column name inside a message

STEP_LABELS = {"upload": "Uploading file", "read": "Reading rows", "check": "Checking rows", "match": "Matching software",
               "save": "Saving systems", "problems": "Checking for known problems", "risk": "Updating your risk", "done": "Done"}
READ_STEPS = ("upload", "read", "check", "match")
SAVE_STEPS = ("save", "problems", "risk", "done")

# Extra columns that name more software on the same system. Keys are header_key() forms.
PROGRAM_KINDS = {"server": "server", "web server": "server", "webserver": "server", "app server": "server",
                 "application server": "server", "database": "database", "db": "database", "os": "os",
                 "operating system": "os", "framework": "framework", "website web app": "app", "website": "app",
                 "web app": "app", "application": "app", "app": "app", "cms": "app"}
ROLE_WORDS = {"app": "app", "server": "server", "database": "database", "os": "operating system", "framework": "framework"}

TIER_WORDS = {"critical": "critical", "crit": "critical", "very high": "critical", "high": "high", "hi": "high",
              "medium": "medium", "med": "medium", "moderate": "medium", "normal": "medium", "mid": "medium",
              "low": "low", "lo": "low", "minor": "low"}
YES_WORDS = TRUE_WORDS | {"internet", "public", "online", "external", "exposed"}
NO_WORDS = FALSE_WORDS | {"internal", "offline", "private", "lan", "local"}

# A version that looks like this server's own version numbers (CSV-1: the owner's file put the SERVER's version in
# the single "version" column). Checked against the server name in lower case.
SERVER_VERSIONS = (
    (("apache http", "httpd", "apache2", "apache web"), r"2\.[024]\.\d+"),
    (("nginx",), r"1\.\d{1,2}\.\d+"),
    (("jetty",), r"(9|10|11|12)\.\d+\.\d+.*"),
    (("tomcat",), r"([7-9]|1[01])\.\d+\.\d+"),
    (("iis", "internet information"), r"(7|7\.5|8|8\.5|10)(\.0)?"),
    (("caddy",), r"2\.\d+\.\d+"),
    (("gunicorn",), r"(19|2[0-9])\.\d+\.\d+"),
    (("puma",), r"[3-7]\.\d+\.\d+"),
    (("lighttpd",), r"1\.4\.\d+"),
    (("litespeed",), r"[5-6]\.\d+(\.\d+)?"),
)
GENERIC_SERVER = ("apache",)   # "Apache" alone usually means the web server too


def looks_like_server_version(server, version):
    name, version = (server or "").lower(), (version or "").strip().lower().lstrip("v")
    if not name or not version:
        return False
    for words, pattern in SERVER_VERSIONS:
        if any(word in name for word in words) or (name in GENERIC_SERVER and words[0] == "apache http"):
            return re.fullmatch(pattern, version) is not None
    return False


# ---------- jobs ----------
_jobs = {}
_lock = threading.Lock()


class Cancelled(Exception):
    pass


class TooSlow(Exception):
    pass


class TooMuch(Exception):
    """The preview would be bigger than MAX_PREVIEW."""


class _Preview:
    """The one way to add anything to what is kept and shown of an upload, from Excel and CSV alike: each part is measured the
    way it is sent to the browser."""
    def __init__(self):
        self.size = 0

    def add(self, part):
        self.size += len(json.dumps(part, ensure_ascii=True))
        if self.size > MAX_PREVIEW:
            raise TooMuch()
        return part


class Busy(Exception):
    """This business already has MAX_WORKING uploads at work."""


def _now():
    return time.time()


def _room(org_id):
    """Called with _lock held: each upload at work needs memory and time."""
    if sum(job["org_id"] == org_id and job["working"] for job in _jobs.values()) >= MAX_WORKING:
        raise Busy


def _new_job(org_id, user_id, filename):
    with _lock:
        for job_id in [j for j, job in _jobs.items() if _now() - job["created"] > JOB_TTL]:
            del _jobs[job_id]
        _room(org_id)
        mine = sorted((job for job in _jobs.values() if job["org_id"] == org_id and not job["working"]), key=lambda job: job["created"])
        for old in mine[:-(MAX_RECENT - 1)]:
            del _jobs[old["id"]]
        while len(_jobs) >= MAX_JOBS:
            del _jobs[min(_jobs, key=lambda j: _jobs[j]["created"])]
        job = {"id": secrets.token_urlsafe(12), "org_id": org_id, "user_id": user_id, "filename": filename[:200],
               "state": "running", "steps": [{"key": key, "label": STEP_LABELS[key], "state": "todo", "detail": ""}
                                             for key in READ_STEPS],
               "progress": {"done": 0, "total": 0}, "preview": None, "result": None, "error": None,
               "cancel": False, "working": True, "created": _now(), "updated": _now(), "systems": None, "existing": None}
        _jobs[job["id"]] = job
        return job


def get(job_id, org_id):
    """The job if it belongs to this organisation, else None. A job stuck for STALL_SECONDS is marked failed."""
    job = _jobs.get(job_id)
    if job is None or job["org_id"] != org_id:
        return None
    if job["state"] == "saving" and job.get("saved") and _now() - job["updated"] > STALL_SECONDS:
        _saved_but(job)
    elif job["state"] in ("running", "saving") and _now() - job["updated"] > STALL_SECONDS:
        if job["state"] == "running":
            job["cancel"] = True   # and the work itself stops too
        _fail(job, "This took too long and was stopped. Nothing was lost; please try again.")
    return job


def public(job):
    """What the browser sees (no internal fields)."""
    return {"id": job["id"], "state": job["state"], "filename": job["filename"], "steps": job["steps"],
            "progress": job["progress"], "preview": job["preview"], "result": job["result"], "error": job["error"]}


def _touch(job):
    job["updated"] = _now()
    if job["cancel"]:
        raise Cancelled()
    if job["state"] == "running" and job["updated"] - job["created"] > READ_LIMIT:
        raise TooSlow()


def _step(job, key, state, detail=""):
    for step in job["steps"]:
        if step["key"] == key:
            step["state"], step["detail"] = state, detail
    _touch(job)
    if state == "doing" and STEP_PAUSE:
        time.sleep(STEP_PAUSE)
        _touch(job)


def _fail(job, message):
    job["state"], job["error"] = "error", message
    for step in job["steps"]:
        if step["state"] == "doing":
            step["state"] = "failed"
    job["updated"] = _now()


LATER = "Your systems are saved. The last step, updating your risk, did not finish; CRQ does it again by itself within the hour."


def _saved_but(job):
    """The truth when a step after saving failed: done, with a note; the risk is worked out again in the background."""
    for step in job["steps"]:
        if step["state"] == "doing":
            step["state"] = "failed"
    job["result"] = {**(job["result"] or {}), "note": LATER}
    job["state"], job["updated"] = "done", _now()


def cancel(job):
    """Stop the job. A save that already reached the risk update is finished (it is saved) and can't be cancelled."""
    if job["state"] in ("running", "preview", "saving") and not job.get("saved"):
        job["cancel"] = True
        if job["state"] == "preview":
            job["state"] = "cancelled"
    return bool(job["cancel"]) or job["state"] == "cancelled"


def _run(job, work):
    def target():
        try:
            work()
        except TooSlow:
            _fail(job, "This file takes too long to read, so CRQ stopped. Nothing was saved. Split your list into smaller files and try again.")
        except TooMuch:
            _fail(job, "The texts in this file are too long together. Nothing was saved. Keep only the columns CRQ needs, or split your list into smaller files.")
        except Cancelled:
            if job["state"] == "error":   # it was stopped because it did not move: that message stays
                return
            job["state"] = "cancelled"
            for step in job["steps"]:
                if step["state"] == "doing":
                    step["state"] = "todo"
        except Exception:   # never a spinner forever: any surprise becomes a clear error with "try again"
            log.exception("CSV upload job %s failed", job["id"])
            if job.get("saved"):   # C4: the systems ARE in the list; only a later step failed
                _saved_but(job)
                return
            _fail(job, "Something went wrong while reading your file. Nothing was saved; please try again.")
        finally:
            job["working"] = False
    job["working"] = True
    threading.Thread(target=target, name=f"crq-upload-{job['id'][:6]}", daemon=True).start()


# ---------- reading ----------
SAVE_AGAIN = "Save your list as Excel (.xlsx) or as \"CSV UTF-8\", then upload that file."


def decode(raw):
    if len(raw) > csv_import.MAX_BYTES:
        return None, f"The file is bigger than {csv_import.MAX_BYTES // 1_000_000} MB."
    for encoding in ("utf-8-sig", "cp1252"):   # cp1252: Excel's plain "CSV" on Windows
        try:
            content = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        return None, f"This doesn't look like a text CSV file. {SAVE_AGAIN}"
    if "\x00" in content:
        return None, f"This is not a CSV or Excel file. {SAVE_AGAIN}"
    try:
        lines = csv_import.read_lines(content)
    except csv.Error:
        return None, f"This file could not be read as a CSV. {SAVE_AGAIN}"
    if not lines or not any(cell.strip() for cell in lines[0]):
        return None, excel.EMPTY
    return lines, None


def plan_columns(header):
    """Which column means what. Returns (used {column: index}, programs [(index, role, label)], notes)."""
    used, programs, notes = {}, [], []
    if len(header) > excel.MAX_COLUMNS:
        header = header[:excel.MAX_COLUMNS]
        notes.append(f"Only the first {excel.MAX_COLUMNS} columns were read.")
    for index, cell in enumerate(header):
        label = cell.strip()[:MAX_QUOTE]
        if not label:
            continue
        key = csv_import.header_key(label)
        column = csv_import.ALIASES.get(key)
        if column:
            if column in used:
                notes.append(f"Column '{label}' was not used: '{header[used[column]].strip()[:MAX_QUOTE]}' already gives the "
                             f"{csv_import.LABEL[column].lower()}.")
            else:
                used[column] = index
        elif key in PROGRAM_KINDS and len(programs) < MAX_PROGRAM_COLUMNS:
            programs.append((index, PROGRAM_KINDS[key], label))
        else:
            notes.append(f"Column '{label}' was not used (CRQ does not need it).")
    # a column called just "Name": the program when the computers have their own column, else the system (M5)
    plain = next((i for i, cell in enumerate(header) if cell.strip().lower() == "name"), None)
    if plain is not None:
        meaning = "asset_name" if "asset_name" not in used else "product" if "product" not in used else None
        if meaning:
            used[meaning] = plain
            notes = [note for note in notes if not note.startswith(f"Column '{header[plain].strip()}' was not used")]
            notes.append(f"Column '{header[plain].strip()}' was read as the {csv_import.LABEL[meaning].lower()}.")
    return used, programs, notes


def tier_of(value):
    return TIER_WORDS.get(" ".join(str(value or "").lower().replace("_", " ").replace("-", " ").split()))


def yes_no(value):
    word = str(value or "").strip().lower()
    return True if word in YES_WORDS else False if word in NO_WORDS else None


def default_loss(tier, sizes):
    """CSV-1: no loss given → the preset size for its importance (critical Large, high Medium, medium Small, low half
    of Small), range likely/4 to 3×likely, the same shape as the presets."""
    from app.customer.business import loss_range
    if tier not in TIERS:
        return None
    likely = sizes["small"] * 0.5 if tier == "low" else sizes[{"critical": "large", "high": "medium", "medium": "small"}[tier]]
    return {**loss_range(likely), "default": True}


DEFAULT_WORDS = {"critical": "Large", "high": "Medium", "medium": "Small", "low": "Very small"}


def loss_words(loss, tier):
    if not loss:
        return "not known yet"
    from app.customer.profile import rupees as short
    text = short(loss["loss_likely_inr"])
    return f"{text} ({DEFAULT_WORDS[tier].lower()}, default for {tier})" if loss.get("default") else text


def _program(product, version, role, vendor=""):
    from app.intel.names import match
    found = match(vendor, product)
    return {"vendor": vendor or (found.vendor if found else ""), "product": product, "version": version or None,
            "role": role, "known": found is not None}


def read_system(number, cells, used, programs, sizes, doubts=None, releases_of=None, hidden=False):
    """One CSV row → one system (not saved). Problems are plain words; a system with problems is not saved
    unless the owner fixes them in the preview. Excel only: doubts (excel.Sheet.doubts) and releases_of(vendor, product)
    for a version that Excel may have changed, hidden: this row is hidden in Excel, so it is not ticked to save."""
    def at(index):   # cut just above the longest text allowed: "too long" is still noticed, and nothing longer is kept
        return csv_import.unescape_cell(cells[index].strip()[:MAX_TEXT + 2])[:MAX_TEXT + 1] if index is not None and index < len(cells) else ""

    def cell(column):
        return at(used.get(column))

    problems, notes, warnings = [], [], []
    if hidden:
        warnings.append("This row is hidden in Excel. Tick it if you want to save it.")
    name = cell("asset_name")
    if not name:
        problems.append("The system has no name. Type one or skip this row.")
    tier_raw, tier = cell("criticality"), tier_of(cell("criticality"))
    if "criticality" not in used:
        tier = "medium"
        notes.append("No 'How important' column: set to medium (change it if needed).")
    elif tier is None:
        problems.append(f"'How important' should be low, medium, high or critical; it says '{tier_raw[:MAX_QUOTE]}'." if tier_raw
                        else "'How important' is empty: pick low, medium, high or critical.")
    internet_raw, internet = cell("internet_facing"), yes_no(cell("internet_facing"))
    if "internet_facing" not in used:
        internet = False
        notes.append("No 'Reachable from internet' column: set to No (change it if needed).")
    elif internet is None:
        problems.append(f"'Internet' should be Yes or No; it says '{internet_raw[:MAX_QUOTE]}'." if internet_raw
                        else "'Internet' is empty: pick Yes or No.")
    for label, value in (("Name", name), ("Type", cell("asset_type")), ("Person in charge", cell("owner"))):
        errors = []
        check_text(label, value, False, errors)
        problems.extend(f"{e}." for e in errors)

    amounts, amount_errors = [parse_amount(part, cell(f"loss_{part}_inr"), []) for part in ("low", "likely", "high")], []
    raw_amounts = [cell(f"loss_{part}_inr") for part in ("low", "likely", "high")]
    for part, raw in zip(("low", "likely", "high"), raw_amounts):
        parse_amount(f"Loss {part}", raw, amount_errors)
    loss = None
    if amount_errors:
        problems.extend(f"{e}." for e in amount_errors)
    elif all(a is not None for a in amounts):
        low, likely, high = amounts
        if not low <= likely <= high:
            problems.append("The three loss amounts should go low ≤ likely ≤ high.")
        else:
            loss = {"loss_low_inr": low, "loss_likely_inr": likely, "loss_high_inr": high, "default": False}
    elif any(a is not None for a in amounts):
        likely = amounts[1] if amounts[1] is not None else next(a for a in amounts if a is not None)
        from app.customer.business import loss_range
        loss = {**loss_range(likely), "default": False}
        notes.append("Only part of the loss was given: CRQ used it as the likely cost (range ¼× to 3×).")
    if loss is None and not amount_errors:
        loss = default_loss(tier, sizes)

    # programs: the main product, then the extra program columns
    product, version, vendor = cell("product"), cell("version"), cell("vendor")
    found = []
    if product:
        found.append(_program(product, None, "app", vendor))
    elif version or vendor:
        notes.append("A version or maker is given without a software name; it was not used.")
    for index, role, label in programs:
        value = at(index)
        if not value:
            continue
        if any(value.lower() == p["product"].lower() for p in found):
            continue   # e.g. 'Website / web app' = 'product': a repeat, not a second program
        found.append(_program(value, None, role))
    for p in found:
        if len(p["product"]) > MAX_TEXT:
            problems.append(f"The software name '{p['product'][:40]}…' is too long.")
    for label, value in (("version", version), ("software maker", vendor)):
        if len(value) > MAX_TEXT:
            problems.append(f"The {label} '{value[:40]}…' is too long.")
    doubt = (doubts or {}).get((number, used.get("version")))
    if doubt and found:   # never guess what Excel changed: the version stays empty, and an update keeps the version CRQ has
        receivers = [found[0], *([p for p in found if p["role"] != "app"][:1] if found[0]["role"] == "app" else [])]
        for p in receivers:
            warning = excel.version_doubt(doubt, p["product"], releases_of(p["vendor"], p["product"]))
            if warning:
                warnings.append(warning)
                version = ""
                for other in receivers:
                    other["unsure"] = True
                break
    version_choice = None
    servers = [i for i, p in enumerate(found) if p["role"] != "app"]
    if version and found:
        if found[0]["role"] == "app" and servers:
            server = found[servers[0]]
            looks = looks_like_server_version(server["product"], version)
            version_choice = {"value": version, "app": 0, "server": servers[0], "looks_like_server": looks}
        else:
            found[0]["version"] = version
    return {"key": str(number), "rows": [number], "name": name, "asset_type": cell("asset_type") or "system",
            "criticality": tier, "internet_facing": internet, "owner": cell("owner") or None, "loss": loss,
            "programs": found, "version_choice": version_choice, "problems": problems, "notes": notes, "warnings": warnings, "skip": hidden}


def _merge(systems):
    """Rows with the same system name (the old one-row-per-program format) become one system."""
    by_name, merged, known = {}, [], {}   # known: what each system already has (a set, so many rows stay fast)
    for system in systems:
        key = (system["name"].lower(), system["skip"]) if system["name"] else None   # a hidden row never joins a visible one
        first = by_name.get(key) if key else None
        if first is None or first["version_choice"] or system["version_choice"]:
            if key and first is None:
                by_name[key] = system
            elif key:
                system["problems"].append(f"'{system['name']}' is also on row {first['rows'][0]}. Change the name or skip one.")
            merged.append(system)
            continue
        first["rows"].extend(system["rows"])
        have = known.setdefault(id(first), {(p["product"].lower(), p["version"]) for p in first["programs"]})
        for program in system["programs"]:
            if (program["product"].lower(), program["version"]) not in have:
                have.add((program["product"].lower(), program["version"]))
                first["programs"].append(program)
        first["problems"].extend(system["problems"])
        first["warnings"].extend(w for w in system["warnings"] if w not in first["warnings"])
    for system in merged:   # a hidden row with the name of a visible one: ticking it needs another name
        shown = by_name.get((system["name"].lower(), False)) if system["skip"] and system["name"] else None
        if shown:
            system["problems"].append(f"'{system['name']}' is also on row {shown['rows'][0]}. Change the name or skip one.")
    return merged


def apply_version_choice(system, version_for):
    choice = system["version_choice"]
    if not choice:
        return
    for index in (choice["app"], choice["server"]):
        system["programs"][index]["version"] = None
    system["programs"][choice["server"] if version_for == "server" else choice["app"]]["version"] = choice["value"]


def _sizes(db, org_id):
    from app.customer import business, profile
    return business.presets(profile.org_profile(db, org_id))


def _existing(db, org_id):
    return {name.lower() for name in db.scalars(select(func.lower(Asset.name)).where(Asset.org_id == org_id))}


def preview_of(job, shown):
    systems, existing = job["systems"], job["existing"]
    counts = {"name": {}}
    for s in systems:
        counts["name"][s["name"].lower()] = counts["name"].get(s["name"].lower(), 0) + 1
    lines = []
    for s in systems:
        problems = list(s["problems"])
        known = bool(s["name"]) and s["name"].lower() in existing
        if known:
            problems.append(f"'{s['name']}' is already in your list. Tick \"Update existing systems\" to update it, or leave it as it is.")
        lines.append(shown.add({**{k: v for k, v in s.items() if k != "problems"}, "problems": problems, "existing": known,
                                "loss_words": loss_words(s["loss"], s["criticality"]) if s["criticality"] else "–"}))
    return lines


def kind_and_problem(raw):
    return (None, f"The file is bigger than {csv_import.MAX_BYTES // 1_000_000} MB.") if len(raw) > csv_import.MAX_BYTES else excel.kind_of(raw)


def _releases(engine, vendor, product):
    """Every version number CRQ knows for a program: to tell if a number in Excel can only be that version."""
    from app.intel.names import match
    from app.inventory import catalogue
    found = match(vendor, product)
    if found is None:
        return ()
    with Session(engine) as db:
        return tuple(dict.fromkeys([*catalogue.release_versions(found.entry_id), *catalogue.fix_versions(db, found.entry_id)]))


def start_read(engine, org_id, user_id, filename, raw):
    job = _new_job(org_id, user_id, filename)

    def work():
        _step(job, "upload", "done", f"{len(raw):,} bytes")
        _step(job, "read", "doing")
        sheet, kind, problem = None, *kind_and_problem(raw)
        if kind == "excel":
            sheet, problem = excel.read(raw, lambda: _touch(job))
        elif kind:
            lines, problem = decode(raw)
        if problem:
            _fail(job, problem)
            return
        header = sheet.header if sheet else lines[0]
        rows = sheet.rows if sheet else [(n, cells) for n, cells in enumerate(lines[1:], start=2) if any(c.strip() for c in cells)]
        if not rows:
            _fail(job, "The file has a header row but no systems under it.")
            return
        if len(rows) > csv_import.MAX_ROWS:
            _fail(job, f"The file has {len(rows):,} rows; the limit is {csv_import.MAX_ROWS:,}. Split it into smaller files.")
            return
        used, programs, notes = plan_columns(header)
        notes = (sheet.notes if sheet else []) + notes
        if "asset_name" not in used and "product" not in used:
            named = ", ".join(f"'{cell.strip()[:40]}'" for cell in header[:8] if cell.strip())
            _fail(job, f"CRQ could not find a system name column or a software name column. The first row of your file says: {named}. "
                       "Call one column 'System name' and one 'Software name' (or start from the template), then upload it again.")
            return
        job["steps"][1]["label"] = f"Reading {len(rows)} rows"
        _step(job, "read", "done", f"{len(rows)} rows, {len(header)} columns")
        job["progress"] = {"done": 0, "total": len(rows)}
        _step(job, "check", "doing")
        with Session(engine) as db:
            sizes, existing = _sizes(db, org_id), _existing(db, org_id)
        if "asset_name" not in used:
            used = {**used, "asset_name": used["product"]}
            notes.append("No system name column: each system is named after its software.")
        systems, kept = [], _Preview()
        releases_of = lru_cache(maxsize=None)(lambda vendor, product: _releases(engine, vendor, product))
        for done, (number, cells) in enumerate(rows, start=1):
            systems.append(kept.add(read_system(number, cells, used, programs, sizes, sheet.doubts, releases_of, number in sheet.hidden)
                                    if sheet else read_system(number, cells, used, programs, sizes)))
            job["progress"] = {"done": done, "total": len(rows)}
            job["steps"][2]["label"] = f"Checking rows ({done}/{len(rows)})"
            _touch(job)
            if ROW_PAUSE:
                time.sleep(ROW_PAUSE)
        _step(job, "check", "done", f"{len(rows)}/{len(rows)}")
        _step(job, "match", "doing")
        systems = _merge(systems)
        choices = [s["version_choice"] for s in systems if s["version_choice"]]
        version_for = "server" if choices and sum(c["looks_like_server"] for c in choices) * 2 >= len(choices) else "app"
        for s in systems:
            apply_version_choice(s, version_for)
        product_at = used.get("product")
        for index, role, label in programs:
            values = [(cells[index].strip().lower() if index < len(cells) else "",
                       cells[product_at].strip().lower() if product_at is not None and product_at < len(cells) else "")
                      for _, cells in rows]
            if product_at is not None and all(not value or value == product for value, product in values):
                notes.append(f"Column '{label}' was not used: it only repeats '{header[product_at].strip()[:MAX_QUOTE]}'.")
        programs_total = sum(len(s["programs"]) for s in systems)
        known = sum(p["known"] for s in systems for p in s["programs"])
        job["systems"], job["existing"] = systems, existing
        job["notes"] = notes
        question = None
        if choices:
            sample = next(s for s in systems if s["version_choice"])
            app_name = sample["programs"][sample["version_choice"]["app"]]["product"]
            server_name = sample["programs"][sample["version_choice"]["server"]]["product"]
            looks = sum(c["looks_like_server"] for c in choices)
            question = {"default": version_for, "rows": len(choices),
                        "text": "Your file has one 'version' column next to the software and the server. Which one is it for?",
                        "why": (f"We picked the server: {looks} of {len(choices)} versions look like server versions "
                                f"(for example {sample['version_choice']['value']} for {server_name}). Change it if that is wrong.")
                        if version_for == "server" else
                               (f"We picked the software (for example {app_name}): the versions don't look like server "
                                "versions. Change it if that is wrong."),
                        "options": {"server": "The server (e.g. Apache, Nginx)", "app": "The software (e.g. WordPress)"}}
        _step(job, "match", "done", f"{known} of {programs_total} programs recognised")
        shown = _Preview()
        job["preview"] = {"systems": preview_of(job, shown), "notes": shown.add(notes), "version_question": shown.add(question),
                          "totals": {"rows": len(rows), "systems": len(systems), "programs": programs_total,
                                     "recognised": known,
                                     "existing": sum(1 for s in systems if s["name"] and s["name"].lower() in job["existing"])}}
        job["state"] = "preview"
        job["updated"] = _now()

    _run(job, work)
    return job


# ---------- saving ----------
def _apply_edit(system, edit, sizes):
    """The owner's fixes from the preview: name, importance, internet, skip."""
    if not isinstance(edit, dict):
        return
    system["skip"] = bool(edit.get("skip", system["skip"]))
    if "name" in edit:
        system["name"] = str(edit["name"] or "").strip()[:MAX_TEXT + 1]
        system["problems"] = [p for p in system["problems"] if "no name" not in p and "is also on row" not in p]
    if "criticality" in edit:
        tier = tier_of(edit["criticality"])
        if tier:
            system["problems"] = [p for p in system["problems"] if "How important" not in p]
            if system["loss"] is None or system["loss"].get("default"):
                system["loss"] = default_loss(tier, sizes)
            system["criticality"] = tier
    if "internet_facing" in edit:
        value = edit["internet_facing"] if isinstance(edit["internet_facing"], bool) else yes_no(edit["internet_facing"])
        if value is not None:
            system["internet_facing"] = value
            system["problems"] = [p for p in system["problems"] if "'Internet'" not in p]


def update_asset(db, org_id, system):
    """Deep test: an uploaded row whose name is already in the list updates that system (type, importance, internet,
    its programs; the ₹ range only when the file gave one). Returns the number of programs linked."""
    asset = db.scalar(select(Asset).where(Asset.org_id == org_id, func.lower(Asset.name) == system["name"].lower()))
    if asset is None:
        return 0
    asset.asset_type = system["asset_type"][:MAX_TEXT] or asset.asset_type
    asset.criticality_tier, asset.internet_facing = system["criticality"], system["internet_facing"]
    if system["owner"]:
        asset.owner = system["owner"]
    loss = system["loss"] or {}
    if loss and not loss.get("default"):
        asset.loss_low_inr, asset.loss_likely_inr, asset.loss_high_inr = (loss.get(k) for k in ("loss_low_inr", "loss_likely_inr", "loss_high_inr"))
    links, seen = [], set()
    has = {s.product.lower(): s for s in asset.software}
    for p in system["programs"]:
        software = has.get(p["product"].lower()) if p.get("unsure") else None   # Excel changed it: keep the version CRQ has
        software = software or get_or_create_software(db, p["vendor"], p["product"], p["version"])
        if id(software) not in seen:
            seen.add(id(software))
            links.append(software)
    asset.software = links
    db.flush()
    tag_links(db, asset.id, "imported")
    return len(links)


def start_save(engine, job, scope, edits, version_for, update_existing=False):
    with _lock:
        if job["state"] != "preview":
            return False
        _room(job["org_id"])
        job["state"], job["error"], job["working"] = "saving", None, True
    job["steps"].extend({"key": key, "label": STEP_LABELS[key], "state": "todo", "detail": ""} for key in SAVE_STEPS)

    def work():
        from app.intel import lookup
        from app.services import audit
        from app.services.assessment import recalculate_risk
        with Session(engine) as db:
            sizes = _sizes(db, job["org_id"])
            existing = _existing(db, job["org_id"])
            choice = version_for if version_for in ("server", "app") else (job["preview"]["version_question"] or {}).get("default")
            ready, skipped, taken, updates = [], [], set(existing), []
            for system in job["systems"]:
                _apply_edit(system, (edits or {}).get(system["key"]), sizes)
                apply_version_choice(system, choice)
                if (update_existing and not system["skip"] and not system["problems"] and system["name"]
                        and system["name"].lower() in existing and system["name"].lower() not in {u["name"].lower() for u in updates}):
                    updates.append(system)   # deep test: "Update existing systems" for names already in the list
                    continue
                reason = ("you chose to skip it" if system["skip"] else
                          system["problems"][0] if system["problems"] else
                          "it has no name" if not system["name"] else
                          f"'{system['name']}' is already in your list" if system["name"].lower() in taken else None)
                if reason:
                    skipped.append({"rows": system["rows"], "name": system["name"] or "(no name)", "reason": reason})
                    continue
                taken.add(system["name"].lower())
                ready.append(system)
            label = f"Saving {len(ready)} systems"
            job["steps"][len(READ_STEPS)]["label"] = label
            _step(job, "save", "doing")
            saved_programs = 0
            for system in ready:
                loss = system["loss"] or {}
                asset = Asset(id=new_asset_id(), source="imported", org_id=job["org_id"], name=system["name"],
                              asset_type=system["asset_type"][:MAX_TEXT], owner=system["owner"],
                              criticality_tier=system["criticality"], internet_facing=system["internet_facing"],
                              loss_low_inr=loss.get("loss_low_inr"), loss_likely_inr=loss.get("loss_likely_inr"),
                              loss_high_inr=loss.get("loss_high_inr"))
                links, seen = [], set()
                for p in system["programs"]:
                    software = get_or_create_software(db, p["vendor"], p["product"], p["version"])
                    if id(software) not in seen:
                        seen.add(id(software))
                        links.append(software)
                asset.software = links
                db.add(asset)
                db.flush()
                tag_links(db, asset.id, "imported")
                saved_programs += len(links)
                _touch(job)
            for system in updates:
                saved_programs += update_asset(db, job["org_id"], system)
                _touch(job)
            db.commit()
            job["saved"], job["cancel"] = True, False   # C4: saved; whatever happens below, nobody is told "nothing was saved"
            job["result"] = {"saved_systems": len(ready), "saved_programs": saved_programs, "skipped": skipped,
                             "version_for": choice, "updated_systems": len(updates),
                             "names": [system["name"] for system in ready + updates]}   # the list of THIS file's systems
            _step(job, "save", "done", f"{len(ready)} systems, {saved_programs} programs"
                  + (f", {len(updates)} updated" if updates else ""))
            audit.record(scope, "inventory.import", job["filename"], {"assets": len(ready), "software_rows": saved_programs,
                                                                      "skipped": len(skipped), "version_for": choice})
            _step(job, "problems", "doing")
            queued = lookup.prepare(db, job["org_id"]) if ready or updates else []   # saved copies now; NVD itself later, in the background
            db.commit()
            _step(job, "problems", "done", f"{len(queued)} programs will be checked online in the background" if queued else "")
            _step(job, "risk", "doing")
            if ready or updates:
                recalculate_risk(db, org_id=job["org_id"])   # once, at the end
            _step(job, "risk", "done")
        _step(job, "done", "done", f"{len(ready)} systems saved" + (f", {len(skipped)} skipped" if skipped else ""))
        job["state"] = "done"

    _run(job, work)
    return True
