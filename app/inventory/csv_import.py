"""CSV import with a downloadable template (S2-T2).

One CSV row = one asset + one program on it. An asset with three programs takes three rows with
the same asset details; an asset with no software takes one row with the software columns empty.
Row numbers in messages are spreadsheet row numbers (the header is row 1).

All or nothing: if any row has an ERROR, nothing is saved. WARNINGS never block the import.
Cells are stored as plain text; they are never run as formulas here, and S7-T6 makes them
harmless when CRQ exports them again (an apostrophe in front of = + - @). unescape_cell removes that
one apostrophe on import, so a CRQ export re-imports exactly.
"""
import csv
import io
import re

from sqlalchemy import func, select

from app.db.models import Asset
from app.inventory.store import get_or_create_software, new_asset_id, tag_links
from app.inventory.validation import software_key, validate_asset, validate_software

MAX_BYTES = 1_000_000
MAX_ROWS = 5_000

ASSET_COLUMNS = ("asset_name", "asset_type", "criticality", "internet_facing", "owner",
                 "loss_low_inr", "loss_likely_inr", "loss_high_inr")
SOFTWARE_COLUMNS = ("vendor", "product", "version")
COLUMNS = ASSET_COLUMNS + SOFTWARE_COLUMNS
REQUIRED_COLUMNS = ("asset_name", "asset_type", "criticality", "internet_facing", "product")

# R1-C: the template uses plain column names an owner understands; the old technical names (and CRQ's own
# export) are still accepted. FRIENDLY[i] is the plain name of COLUMNS[i].
FRIENDLY = ("System name", "Type", "How important (low/medium/high/critical)", "Reachable from internet (yes/no)",
            "Person in charge", "Loss if hit – low ₹", "Loss if hit – likely ₹", "Loss if hit – high ₹",
            "Software maker", "Software name", "Version")
LABEL = {column: friendly.split(" (")[0] for column, friendly in zip(COLUMNS, FRIENDLY)}
ALIASES = {
    **{column: column for column in COLUMNS},
    **{friendly: column for column, friendly in zip(COLUMNS, FRIENDLY)},
    "system": "asset_name", "how important": "criticality",
    "importance": "criticality", "reachable from internet": "internet_facing", "online": "internet_facing",
    "internet facing": "internet_facing", "loss if hit low": "loss_low_inr", "loss if hit likely": "loss_likely_inr",
    "loss if hit high": "loss_high_inr", "software": "product", "maker": "vendor",
    # CSV-1: more plain headers owners type
    "internet": "internet_facing", "public": "internet_facing", "exposed to internet": "internet_facing",
    "asset": "asset_name", "asset name": "asset_name", "system name": "asset_name",
    "criticality": "criticality", "priority": "criticality", "software name": "product", "program": "product",
    "software version": "version", "vendor": "vendor",
    # M5 (user test): headers written by inventory tools and by hand
    **{name: "asset_name" for name in ("computer", "computer name", "computername", "pc", "pc name", "device", "device name", "devicename",
                                       "machine", "machine name", "host", "host name", "hostname", "endpoint", "asset tag", "systems")},
    **{name: "product" for name in ("displayname", "display name", "programme", "program name", "programs", "application name", "app name",
                                    "installed software", "software title", "product name", "package", "package name")},
    **{name: "version" for name in ("ver", "ver.", "v", "displayversion", "display version", "version number", "app version", "product version",
                                    "program version", "installed version", "release")},
    **{name: "vendor" for name in ("publisher", "manufacturer", "developer", "company")},
}


def header_key(cell):
    """Normalise a header cell: "Loss if hit – low ₹" → "loss if hit low"; "asset_name" stays "asset_name"."""
    cell = cell.strip().lower()
    if cell in ALIASES:
        return cell
    words = "".join(ch if ch.isalnum() or ch == "_" else " " for ch in cell.split("(")[0].replace("₹", " "))
    return " ".join(words.split())


ALIASES = {header_key(name) if name not in COLUMNS else name: column for name, column in ALIASES.items()}

# The checks in app.inventory.validation name the technical fields; the CSV messages use the plain column names.
MESSAGE_WORDS = (
    ("loss_low", LABEL["loss_low_inr"]), ("loss_likely", LABEL["loss_likely_inr"]), ("loss_high", LABEL["loss_high_inr"]),
    ("internet_facing", LABEL["internet_facing"]), ("criticality", LABEL["criticality"]),
)


def friendly(message):
    for technical, label in MESSAGE_WORDS:
        message = message.replace(technical, f"'{label}'")
    for start, label in (("name ", "asset_name"), ("type ", "asset_type"), ("owner ", "owner"), ("vendor ", "vendor"),
                         ("product ", "product"), ("version ", "version")):
        if message.startswith(start) and not message.startswith("version of"):
            message = f"'{LABEL[label]}' " + message[len(start):]
    message = message.replace("product is missing (vendor or version given without a product)",
                              f"'{LABEL['product']}' is missing (a maker or version is filled in without it)")
    message = message.replace("(type, criticality, 'Reachable from internet', owner and losses must be the same on every row of one asset)",
                              "(type, importance, internet, person in charge and losses must be the same on every row of one system)")
    return message


TEMPLATE_ROWS = (
    ("Office website", "web app", "high", "yes", "Priya", "200000", "500000", "2000000", "WordPress", "WordPress", "6.4.2"),
    ("Office website", "web app", "high", "yes", "Priya", "200000", "500000", "2000000", "Apache", "HTTP Server", "2.4.58"),
    ("Accounts PC", "desktop", "critical", "no", "Ramesh", "100000", "300000", "1500000", "Tally Solutions", "TallyPrime", ""),
)


def template_csv(friendly=True):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(FRIENDLY if friendly else COLUMNS)
    writer.writerows(TEMPLATE_ROWS)
    return out.getvalue()


class ImportResult:
    def __init__(self):
        self.errors, self.warnings = [], []
        self.assets, self.software_rows = 0, 0

    @staticmethod
    def entry(row, message):
        message = friendly(message)
        return {"row": row, "message": message, "text": f"Row {row}: {message}" if row else message}

    def error(self, row, message):
        self.errors.append(self.entry(row, message))

    def warning(self, row, message):
        self.warnings.append(self.entry(row, message))

    def as_dict(self):
        return {"ok": not self.errors, "imported_assets": self.assets if not self.errors else 0,
                "imported_software": self.software_rows if not self.errors else 0,
                "errors": self.errors, "warnings": self.warnings}


def read_lines(content):
    """The cells of a CSV text. The separator is found from the file itself: Excel in many countries writes ";" and
    inventory tools write tabs (M5). "sep=;" in the first line (Excel's own hint) wins."""
    hint = re.match(r"\s*sep=(.)\r?\n", content, re.I)
    if hint:
        return list(csv.reader(io.StringIO(content[hint.end():], newline=""), delimiter=hint.group(1)))
    first = content.lstrip("\r\n").split("\n", 1)[0]

    def score(separator):
        cells = next(csv.reader([first], delimiter=separator), [])
        return (sum(header_key(cell) in ALIASES for cell in cells if cell.strip()), len(cells))
    best = max((",", ";", "\t", "|"), key=score)
    return list(csv.reader(io.StringIO(content, newline=""), delimiter=best))


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def unescape_cell(cell):
    """Undo S7-T6's CSV-injection guard: "'=x" (as CRQ exports it) is read back as "=x"."""
    return cell[1:] if cell.startswith("'") and cell[1:].startswith(FORMULA_START) else cell


def read_rows(raw, result):
    """Decode and split the file. Returns a list of (row number, dict), or None on a file-level error."""
    if len(raw) > MAX_BYTES:
        result.error(None, f"file is bigger than {MAX_BYTES // 1_000_000} MB")
        return None
    try:
        content = raw.decode("utf-8-sig")   # utf-8-sig: Excel's "CSV UTF-8" adds an invisible marker
    except UnicodeDecodeError:
        result.error(None, "file is not UTF-8 text; in Excel use Save As → \"CSV UTF-8\"")
        return None
    if "\x00" in content:
        result.error(None, "file is not a CSV text file")
        return None
    try:
        lines = read_lines(content)
    except csv.Error as problem:
        result.error(None, f"file is not valid CSV ({problem})")
        return None
    if not lines or not any(cell.strip() for cell in lines[0]):
        result.error(None, "file is empty; download the template and fill it in")
        return None
    raw_header = [cell.strip() for cell in lines[0]]
    header = [ALIASES.get(header_key(cell), header_key(cell)) for cell in raw_header]
    missing = [column for column in REQUIRED_COLUMNS if column not in header]
    if missing:
        result.error(1, f"missing column(s): {', '.join(repr(LABEL[c]) for c in missing)}; use the template's header row")
        return None
    unknown = [cell for cell, column in zip(raw_header, header) if column and column not in COLUMNS]
    if unknown:
        result.warning(1, f"unknown column(s) ignored: {', '.join(unknown)}")
    rows = []
    for number, cells in enumerate(lines[1:], start=2):
        if not any(cell.strip() for cell in cells):
            continue   # blank line
        if len(cells) > len(header):
            result.error(number, f"has {len(cells)} cells but the header has {len(header)} columns")
            continue
        rows.append((number, {column: unescape_cell(cells[i]) if i < len(cells) else "" for i, column in enumerate(header)}))
    if len(rows) > MAX_ROWS:
        result.error(None, f"file has {len(rows)} rows; the limit is {MAX_ROWS:,}")
        return None
    if not rows and not result.errors:
        result.error(None, "file has a header but no data rows")
    return rows


def import_csv(db, org_id, raw):
    """Validate the whole file; save everything into this org only if there are no errors. Returns the result dict."""
    result = ImportResult()
    rows = read_rows(raw, result)
    if rows is None:
        return result.as_dict()

    existing = {name.lower() for name in db.scalars(select(func.lower(Asset.name)).where(Asset.org_id == org_id))}
    assets = {}        # lower-case name -> {"row", "details", "software": [...]}
    seen_software = {}  # (asset, vendor, product, version) -> first row
    for number, row in rows:
        details, errors, warnings = validate_asset({
            "name": row.get("asset_name"), "asset_type": row.get("asset_type"),
            "criticality_tier": row.get("criticality"), "internet_facing": row.get("internet_facing"),
            "owner": row.get("owner"), "loss_low_inr": row.get("loss_low_inr"),
            "loss_likely_inr": row.get("loss_likely_inr"), "loss_high_inr": row.get("loss_high_inr"),
        })
        software, software_errors, software_warnings = validate_software(row)
        for message in errors + software_errors:
            result.error(number, message)
        if errors or software_errors:
            continue
        key = details["name"].lower()
        if key in existing:
            result.error(number, f"asset \"{details['name']}\" is already in the inventory")
            continue
        if key not in assets:
            assets[key] = {"row": number, "details": details, "software": []}
            for message in warnings:
                result.warning(number, message)
        elif assets[key]["details"] != details:
            result.error(number, f"details of \"{details['name']}\" differ from row {assets[key]['row']} "
                                 "(type, criticality, internet_facing, owner and losses must be the same on every row of one asset)")
            continue
        for message in software_warnings:
            result.warning(number, message)
        if software is not None:
            duplicate = (key, *software_key(software))
            if duplicate in seen_software:
                result.error(number, f"duplicate of row {seen_software[duplicate]}")
                continue
            seen_software[duplicate] = number
            assets[key]["software"].append(software)

    if result.errors:
        return result.as_dict()
    for entry in assets.values():
        asset = Asset(id=new_asset_id(), source="imported", org_id=org_id, **entry["details"])
        asset.software = [get_or_create_software(db, s["vendor"], s["product"], s["version"]) for s in entry["software"]]
        db.add(asset)
        db.flush()
        tag_links(db, asset.id, "imported")
        result.assets += 1
        result.software_rows += len(entry["software"])
    db.commit()
    return result.as_dict()
