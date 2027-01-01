"""Excel (.xlsx) lists for the same upload as CSV (app/inventory/upload.py): find the sheet and its header row, and give back
plain text cells. Nothing in the file is ever run: formulas are not calculated (only the result Excel saved is read), macros
are refused, links to other files are not followed.

Reading. The parts a list needs (sheet names, texts, number formats, one sheet) are read as a stream, without keeping the
file's XML in memory. defusedxml reads the XML (no entities, no DTD); openpyxl (free, MIT) knows Excel's dates and number
formats and writes the sample file. openpyxl's own loader is not used for uploads: it opens every sheet and the whole style
table before any limit can be applied.

Limits, so that a small crafted file cannot use up memory or time. One budget (_Work) is shared by everything that is read
from one file: unpacked bytes, rows (empty and repeated ones too), cells and the characters that are kept. On top of it: the
sheets, texts, formats and merged ranges are counted, two sheets may not be the same part, a cell keeps CELL_TEXT characters,
only the two usual zip methods are allowed (Python unpacks those in bounded steps), and `tick` is called for every 64 KB, so
Cancel and the time limit of the upload really stop the work.

Versions. Excel turns "10.10" into the number 10.1 and can turn "7.4" into a date, and the file does not keep what was typed.
So each version that was not saved as text is reported in Sheet.doubts, and version_doubt() decides:
- a date, yes/no or an error is never a version;
- a whole number (11, 2019) is;
- a decimal number only when it is a real release of that program and no other release would look the same in Excel.
Otherwise the version stays empty ("Version needed") with a warning on that row. It is never guessed.
"""
import io
import logging
import posixpath
import re
import zipfile
from datetime import date, datetime
from functools import lru_cache
from types import SimpleNamespace

from app.config import LOGGER_NAME
from app.inventory import csv_import
from app.inventory.validation import MAX_TEXT

log = logging.getLogger(LOGGER_NAME)

MAX_UNPACKED = 20_000_000    # bytes, all parts of the file together
MAX_READ = 30_000_000        # bytes read from one file (the top of the chosen sheet is read twice)
MAX_PARTS = 1_000
MAX_SMALL_PART = 1_000_000   # the list of sheets and where they are
MAX_SHEETS = 50
MAX_ROW_TAGS = 200_000       # rows in the file, also empty ones that only have a colour
MAX_CELLS = 500_000
MAX_TEXTS = 500_000          # different texts in the file
MAX_KEPT = 5_000_000         # characters kept from all cells together
MAX_FORMATS = 70_000         # Excel itself allows 65,490
MAX_MERGES = 20_000
MAX_MERGE_CELLS = 100_000
MAX_COLUMNS = 200
EXCEL_TEXT = 32_767          # the most Excel keeps in one cell
CELL_TEXT = 5 * MAX_TEXT     # more than any field may have, so "too long" is still noticed
CHUNK = 65_536
HEADER_ROWS = 30          # title rows and empty rows above the column names
SAVE_AS = "In Excel choose File → Save As → \"Excel Workbook (.xlsx)\", then upload that file."

OLD_XLS = f"This is an old Excel file (.xls), which CRQ cannot read. Open it in Excel. {SAVE_AS}"
PASSWORD = ("This Excel file is locked with a password, so CRQ cannot open it. Open it in Excel, remove the password "
            "(File → Info → Protect Workbook → Encrypt with Password, and empty the box), save it and upload it again.")
MACROS = f"This Excel file has macros (small programs) in it. CRQ does not open those, to be safe. {SAVE_AS}"
BINARY = f"This is an Excel binary file (.xlsb), which CRQ cannot read. Open it in Excel. {SAVE_AS}"
OPEN_DOCUMENT = "This is an OpenDocument file. Open it, save it as Excel (.xlsx) or CSV, then upload that file."
NOT_A_LIST = "This is not an Excel list. Save your list as Excel (.xlsx) or CSV, then upload that file."
WEB_PAGE = f"This file is a web page with an Excel name. Open it in Excel. {SAVE_AS}"
BROKEN = f"CRQ could not read this Excel file; it may be damaged. Open it in Excel. {SAVE_AS}"
TOO_BIG = "This Excel file is too big when it is opened. Copy only your list into a new Excel file, then upload that one."
PDF = ("This is a PDF, and CRQ cannot read a list from a PDF. Open the list in the program it came from and save it as Excel (.xlsx) "
       "or CSV, or add your systems with \"Pick from list\".")
MANY_SHEETS = f"This Excel file has more than {MAX_SHEETS} sheets. Copy only your list into a new Excel file, then upload that one."
EMPTY = "The file is empty. Download the sample file and fill it in."


def kind_of(raw):
    """What the file really is, whatever its name says: ("excel", None), ("text", None) or (None, what to do)."""
    start = raw[:2048].lstrip(b"\xef\xbb\xbf \t\r\n")
    if raw.startswith(b"%PDF"):
        return None, PDF
    if raw.startswith(b"\xd0\xcf\x11\xe0"):   # the old container: .xls, or a new file with a password
        return None, PASSWORD if "EncryptedPackage".encode("utf-16-le") in raw else OLD_XLS
    if re.match(rb"(<!doctype html|<html|<\?xml[^>]*>\s*(<html|<\?mso|<workbook))", start, re.I):
        return None, WEB_PAGE
    if not raw.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return "text", None
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            parts = archive.infolist()
    except (zipfile.BadZipFile, ValueError, OverflowError, NotImplementedError):
        return None, BROKEN
    names = {part.filename.lower() for part in parts}
    if len(names) != len(parts) or any(part.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for part in parts):
        return None, BROKEN   # the same part twice, or a zip method Excel never uses
    if any(name.endswith("vbaproject.bin") for name in names):
        return None, MACROS
    if "xl/workbook.bin" in names:
        return None, BINARY
    if "xl/workbook.xml" not in names:
        return None, OPEN_DOCUMENT if "content.xml" in names and "mimetype" in names else NOT_A_LIST
    if len(parts) > MAX_PARTS or sum(part.file_size for part in parts) > MAX_UNPACKED:
        return None, TOO_BIG
    if any(part.flag_bits & 1 for part in parts):
        return None, PASSWORD
    return "excel", None


class Sheet:
    """The list that was found. rows: [(Excel's own row number, [text])]; doubts: {(row, column index): (kind, text)} for
    cells that are not plain text, kind "number", "date", "other"; hidden: row numbers hidden in Excel."""
    def __init__(self, header, rows, notes, doubts, hidden):
        self.header, self.rows, self.notes, self.doubts, self.hidden = header, rows, notes, doubts, hidden


class _Stop(Exception):
    """The file is over a limit; the text says what to do."""


class _Enough(Exception):
    """The top of the sheet has been read."""


class _Work:
    """What may still be read from this file. tick: called often; it raises when the upload was cancelled or takes too long."""
    def __init__(self, tick):
        self.tick = tick
        self.left = {"bytes": MAX_READ, "rows": MAX_ROW_TAGS, "cells": MAX_CELLS, "kept": MAX_KEPT, "texts": MAX_TEXTS,
                     "formats": MAX_FORMATS, "merges": MAX_MERGES, "merged": MAX_MERGE_CELLS}

    def spend(self, what, amount=1):
        self.left[what] -= amount
        if self.left[what] < 0:
            raise _Stop(TOO_BIG)


class _Row(dict):
    """{column: text} of one row. Setting a cell is the only way to add text, and it always takes the text from the "kept"
    budget: from the sheet, from the shared texts and when a merged cell is copied down."""
    def __init__(self, work):
        super().__init__()
        self.work = work

    def __setitem__(self, column, text):
        self.work.spend("kept", len(text))
        super().__setitem__(column, text)

    def update(self, *_, **__):
        raise TypeError("set one cell at a time, so that it is counted")

    setdefault = __ior__ = update


def _stream(book, part, handler):
    """Read one XML part in small steps. handler: start(name, attributes), end(name), and the text it asks for with
    handler.keep = True (at most EXCEL_TEXT characters, in handler.text)."""
    from defusedxml import sax
    from xml.sax.handler import ContentHandler

    class Events(ContentHandler):
        def startElement(self, name, attrs):
            handler.start(name.rpartition(":")[2], attrs)

        def endElement(self, name):
            handler.end(name.rpartition(":")[2])

        def characters(self, content):
            if handler.keep and handler.size < EXCEL_TEXT:
                content = content[:EXCEL_TEXT - handler.size]
                handler.size += len(content)
                handler.text.append(content)
    parser = sax.make_parser()
    parser.forbid_dtd = True
    parser.setContentHandler(Events())
    with book.archive.open(part) as source:
        while chunk := source.read(CHUNK):
            book.work.tick()
            book.work.spend("bytes", len(chunk))
            parser.feed(chunk)
    parser.close()


class _Handler:
    def __init__(self):
        self.keep, self.text, self.size = False, [], 0

    def collect(self):
        self.keep, self.text, self.size = True, [], 0

    def start(self, name, attrs):
        pass

    def end(self, name):
        pass


def _clean(text):
    """One line, without double spaces, at most CELL_TEXT characters. ("_x000D_" is how Excel writes a line break.)"""
    return " ".join(re.sub(r"_x000[9AaDd]_", " ", text).replace("\xa0", " ").split())[:CELL_TEXT]


class _Texts(_Handler):
    """The table of texts that cells point to. Each is cleaned once; the cells share it."""
    def __init__(self, work):
        super().__init__()
        self.work, self.found, self.sound = work, [], False

    def start(self, name, attrs):
        if name == "si":
            self.collect()
            self.keep = False
        elif name == "rPh":   # how a Japanese name is read aloud: not part of the text
            self.sound = True
        elif name == "t":
            self.keep = not self.sound

    def end(self, name):
        if name == "t":
            self.keep = False
        elif name == "rPh":
            self.sound = False
        elif name == "si":
            self.work.spend("texts")
            self.found.append(_clean("".join(self.text)))


class _Formats(_Handler):
    """The number format of each cell style: only what is needed to see a date or a made-up way to show a number."""
    def __init__(self, work):
        super().__init__()
        self.work, self.own, self.styles, self.cells = work, {}, [], False

    def start(self, name, attrs):
        if name == "numFmt":
            self.work.spend("formats")
            self.own[int(attrs.get("numFmtId", 0))] = attrs.get("formatCode", "")[:255]
        elif name == "cellXfs":
            self.cells = True
        elif name == "xf" and self.cells:
            self.work.spend("formats")
            self.styles.append(int(attrs.get("numFmtId", 0)))

    def end(self, name):
        if name == "cellXfs":
            self.cells = False


class _Names(_Handler):
    """The sheets ("sheet"), or where each part is ("Relationship"), and if the file counts its dates from 1904."""
    def __init__(self):
        super().__init__()
        self.sheets, self.parts, self.from_1904 = [], {}, False

    def start(self, name, attrs):
        if name == "sheet":
            if len(self.sheets) >= MAX_SHEETS:
                raise _Stop(MANY_SHEETS)
            link = next((value for key, value in attrs.items() if key.rpartition(":")[2] == "id"), "")
            self.sheets.append(SimpleNamespace(title=attrs.get("name", ""), visible=attrs.get("state", "visible") == "visible", link=link, part=None))
        elif name == "Relationship":
            self.parts[attrs.get("Id", "")] = (attrs.get("Type", "").rpartition("/")[2], attrs.get("Target", ""))
        elif name == "workbookPr":
            self.from_1904 = attrs.get("date1904", "") in ("1", "true")


class _Cells(_Handler):
    """The cells of one sheet, as {row: {column: text}}."""
    def __init__(self, book, only_top):
        super().__init__()
        self.book, self.work, self.only_top = book, book.work, only_top
        self.rows, self.doubts, self.hidden, self.merged, self.wide = {}, {}, set(), [], False
        self.row, self.column, self.seen, self.cell = 0, 0, 0, None

    def start(self, name, attrs):
        if name == "c":
            self.work.spend("cells")
            letters = re.match(r"[A-Z]{1,3}(?=\d)", attrs.get("r", ""))
            self.column = _column(letters[0]) if letters else self.column + 1
            self.cell = {"kind": attrs.get("t", "n"), "style": int(attrs.get("s", 0)), "formula": False}
            self.text, self.size = [], 0
        elif name in ("v", "t") and self.cell:
            self.keep = True
        elif name == "f" and self.cell:
            self.cell["formula"] = True
        elif name == "rPh":
            self.cell = None
        elif name == "row":
            self.seen += 1
            self.work.spend("rows")
            self.row, self.column = int(attrs.get("r", self.row + 1)), 0
            if self.only_top and (self.seen > HEADER_ROWS or self.row > HEADER_ROWS):
                raise _Enough
            if attrs.get("hidden") in ("1", "true"):
                self.hidden.add(self.row)
        elif name == "mergeCell" and not self.only_top:
            self.work.spend("merges")
            area = re.fullmatch(r"([A-Z]{1,3})(\d{1,7}):[A-Z]{1,3}(\d{1,7})", attrs.get("ref", ""))
            if area and int(area[3]) > int(area[2]):
                self.merged.append((_column(area[1]) - 1, int(area[2]), int(area[3])))

    def end(self, name):
        if name in ("v", "t"):
            self.keep = False
        elif name == "c" and self.cell:
            cell, self.cell = self.cell, None
            text, doubt = _value(self.book, cell, "".join(self.text))
            if not text and not doubt:
                return
            if self.column > MAX_COLUMNS:
                self.wide = True
                return
            at = self.column - 1
            if self.row not in self.rows:
                self.rows[self.row] = _Row(self.work)
            self.rows[self.row][at] = text
            if doubt:
                self.doubts[self.row, at] = doubt
            if len(self.rows) > csv_import.MAX_ROWS + HEADER_ROWS:
                raise _Stop(f"The file has more than {csv_import.MAX_ROWS:,} rows, which is the limit. Split it into smaller files.")


def _column(letters):
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return number


def _plain(number):
    """11.0 → "11", 10.1 → "10.1" (what Excel shows), never "1e+07"."""
    return str(int(number)) if float(number).is_integer() else format(number, ".15g") if 1e-4 < abs(number) < 1e15 else repr(number)


@lru_cache(maxsize=1024)
def _shown_as(code):
    """What a number format does: "date", "odd" (a made-up way, like 0"."0: what is shown is not what is stored) or "number"."""
    from openpyxl.styles.numbers import is_date_format
    if is_date_format(code):
        return "date"
    return "odd" if re.search(r"[\"\\%/E]", code) or "." in code.split(".", 1)[-1] else "number"


def _value(book, cell, written):
    """(text, doubt) of one cell; doubt: None for text, else (kind, what it says)."""
    from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, from_excel
    kind = cell["kind"]
    if not written:
        return "", ("no_result", "") if cell["formula"] else None
    if kind == "s":
        return book.texts[int(written)], None
    if kind in ("str", "inlineStr"):
        return _clean(written), None
    written = written.strip()[:40]
    if kind == "e":
        return "", ("error", written)
    if kind == "b":
        text = "yes" if written == "1" else "no"
        return text, ("other", text)
    if kind == "d":
        when = datetime.fromisoformat(written.replace("Z", "+00:00"))
    else:
        number = float(written) if re.search(r"[.eE]", written) else int(written)
        shown = _shown_as(book.formats[cell["style"]]) if cell["style"] < len(book.formats) else "number"
        if shown != "date":
            text = _plain(number)
            return text, ("number" if shown == "number" else "date", text)
        try:
            when = from_excel(number, CALENDAR_MAC_1904 if book.from_1904 else CALENDAR_WINDOWS_1900)
        except (OverflowError, ValueError):
            return "", ("date", _plain(number))
    text = f"{when.day} {when:%b %Y}" if isinstance(when, (datetime, date)) else str(when)   # else: a time
    return text, ("date", text)


def _read_sheet(book, sheet, only_top=False):
    cells = _Cells(book, only_top)
    try:
        _stream(book, sheet.part, cells)
    except _Enough:
        pass
    return cells


def _open(archive, tick):
    """The sheets and everything their cells point to, without reading a sheet."""
    from openpyxl.styles.numbers import BUILTIN_FORMATS
    book = SimpleNamespace(archive=archive, work=_Work(tick), texts=[], formats=[])
    for part in ("xl/workbook.xml", "xl/_rels/workbook.xml.rels"):
        if archive.getinfo(part).file_size > MAX_SMALL_PART:
            raise _Stop(TOO_BIG)
    names = _Names()
    _stream(book, "xl/workbook.xml", names)
    _stream(book, "xl/_rels/workbook.xml.rels", names)
    place = {link: target[1:] if target.startswith("/") else posixpath.normpath(f"xl/{target}") for link, (_, target) in names.parts.items()}
    book.from_1904 = names.from_1904
    book.sheets = names.sheets
    for sheet in book.sheets:
        sheet.part = place[sheet.link]
        sheet.is_list = names.parts[sheet.link][0] == "worksheet"   # not a page with only a chart
    if not book.sheets or len({sheet.part for sheet in book.sheets}) != len(book.sheets):
        raise _Stop(BROKEN)   # two sheets that are the same part: Excel never writes that
    for link, (kind, _) in names.parts.items():
        if kind == "sharedStrings" and not book.texts:
            texts = _Texts(book.work)
            _stream(book, place[link], texts)
            book.texts = texts.found
        elif kind == "styles" and not book.formats:
            formats = _Formats(book.work)
            _stream(book, place[link], formats)
            book.formats = [formats.own.get(number) or BUILTIN_FORMATS.get(number, "General") for number in formats.styles]
    return book


def _cells(row):
    return [row.get(index, "") for index in range(max(row, default=-1) + 1)]


def _header_in(book, rows):
    """{how many known column names: row}: 2 = the first row with two or more, 1 = the first row with one; both with a system
    or a software name among them."""
    from app.inventory.upload import plan_columns
    found = {}
    for number in sorted(n for n in rows if n <= HEADER_ROWS):
        book.work.tick()
        used, programs, _ = plan_columns([text if len(text) <= 100 else "" for text in _cells(rows[number])])
        if "asset_name" in used or "product" in used:
            found.setdefault(min(2, len(used) + len(programs)), number)
    return found


SAME_SYSTEM = ("asset_name", "asset_type", "criticality", "internet_facing", "owner", "loss_low_inr", "loss_likely_inr", "loss_high_inr")


def _fill_merged(book, rows, doubts, merged, header_row, used):
    """A cell merged over several rows counts for each of them. When the system name is merged, its other answers (type,
    importance…) count for those rows too where they are empty: it is one system."""
    name_at, end = used.get("asset_name"), max(rows)
    for column, first_row, last_row in merged:
        source = rows.get(first_row)
        if first_row <= header_row or not source or not source.get(column):
            continue
        columns = [used[c] for c in SAME_SYSTEM if c in used] if column == name_at else [column]
        for number in range(first_row + 1, min(last_row, end) + 1):
            book.work.spend("merged")
            row = rows.get(number)
            if not row or not any(row.values()):
                continue
            for index in columns:
                if not row.get(index) and source.get(index):
                    row[index] = source[index]
                    if (first_row, index) in doubts:
                        doubts[number, index] = doubts[first_row, index]


def read(raw, tick=lambda: None):
    """Returns (Sheet, None) or (None, what is wrong and what to do). What `tick` raises goes through to the caller."""
    def safe_tick():
        try:
            tick()
        except Exception as stop:
            raise _Ticked(stop) from stop
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return _read_book(_open(archive, safe_tick))
    except _Ticked as stop:
        raise stop.args[0]
    except _Stop as stop:
        return None, str(stop)
    except Exception as problem:   # a damaged or hostile file can fail anywhere; the content is not logged
        log.info("Excel upload could not be read: %s", type(problem).__name__)
        return None, BROKEN


class _Ticked(Exception):
    """Cancelled or too slow: not a damaged file."""


def _read_book(book):
    from app.inventory.upload import plan_columns
    sheets = [sheet for sheet in book.sheets if sheet.visible and sheet.is_list]
    tops = []
    for sheet in sheets:
        rows = _read_sheet(book, sheet, only_top=True).rows
        tops.append((sheet, rows, _header_in(book, rows)))
    chosen = next(((sheet, found[least]) for least in (2, 1) for sheet, _, found in tops if least in found), None)
    if chosen is None:
        written = [(sheet, top) for sheet, top, _ in tops if top]
        if not written:
            return None, EMPTY
        sheet, top = written[0]
        named = ", ".join(f"'{text[:40]}'" for text in _cells(top[min(top)])[:8] if text)
        where = f"any of the {len(sheets)} sheets" if len(sheets) > 1 else f"the sheet '{sheet.title[:60]}'"
        return None, (f"CRQ could not find a system name column or a software name column in {where}. The first filled row says: {named}. "
                      "Call one column 'System name' and one 'Software name' (or start from the sample file), then upload it again.")
    sheet, header_row = chosen
    cells = _read_sheet(book, sheet)
    rows, doubts, wide = cells.rows, cells.doubts, cells.wide
    header = _cells(rows[header_row])
    used, _, _ = plan_columns(header)
    _fill_merged(book, rows, doubts, cells.merged, header_row, used)
    below = [(number, _cells(row)) for number, row in sorted(rows.items()) if number > header_row and any(row.values())]
    hidden = cells.hidden & {number for number, _ in below}

    notes = []
    others = [s.title[:60] for s in book.sheets if s is not sheet]
    if others:
        notes.append(f"Your file has {len(others) + 1} sheets. CRQ read only '{sheet.title[:60]}', not: "
                     + ", ".join(f"'{name}'" for name in others[:10]) + (f" and {len(others) - 10} more." if len(others) > 10 else "."))
    if header_row > 1:
        notes.append(f"The column names are on row {header_row}; the rows above it were not used.")
    if hidden:
        notes.append(f"{len(hidden)} row{'s are' if len(hidden) > 1 else ' is'} hidden in Excel (row {_few(hidden)}), so not ticked to save. Tick what you want to keep.")
    if wide:
        notes.append(f"Only the first {MAX_COLUMNS} columns were read.")
    lost = {number for (number, _), (kind, _) in doubts.items() if kind == "no_result" and number > header_row}
    if lost:
        notes.append(f"Row {_few(lost)} has a formula without a saved result, read as empty. Open the file in Excel, save it and upload it again.")
    return Sheet(header, below, notes, doubts, hidden), None


def _few(numbers):
    numbers = sorted(numbers)
    return ", ".join(map(str, numbers[:10])) + (f" and {len(numbers) - 10} more" if len(numbers) > 10 else "")


# ---------- versions that Excel may have changed ----------
def sure_of(text, releases):
    """Is the decimal number `text` ("10.1") surely what was typed? Only when it is a real release (or the start of one),
    and the longer form Excel would shorten to the same number ("10.10") is not, also not as the next release to come."""
    zero = re.compile(re.escape(text) + r"0+(?!\d)")
    if not re.fullmatch(r"\d+\.\d+", text) or any(zero.match(r) for r in releases):
        return False
    if not any(r == text or r.startswith(f"{text}.") for r in releases):
        return False
    major, minor = map(int, text.split("."))
    pairs = [(int(m[1]), int(m[2])) for m in (re.match(r"(\d+)\.(\d+)", r) for r in releases) if m]
    if major < max(a for a, _ in pairs):
        return True
    newest = max(b for a, b in pairs if a == major)
    return not newest < minor * 10 <= newest + 12   # 18.1 when 18.3 is the newest: 18.10 may be out soon or already


def version_doubt(doubt, product, releases):
    """None when the version can be used, else the warning for this row. doubt: an entry of Sheet.doubts."""
    kind, shown = doubt
    later = "CRQ left it empty and will ask for it. To keep it, type it again in Excel in a column set to Text."
    if kind == "number":
        if re.fullmatch(r"\d+", shown) or sure_of(shown, releases):
            return None
        if re.fullmatch(r"\d+\.\d+", shown):
            return f"Excel saved the version of {product} as the number {shown}, but it may have been {shown}0. {later}"
        return f"Excel saved the version of {product} as the number {shown}, which is not a version. {later}"
    if kind == "date":
        return f"Excel changed the version of {product} into something else ({shown}). {later}"
    if kind == "no_result":
        return f"The version of {product} is a formula without a saved result. {later}"
    return f"The version of {product} says {shown}, which is not a version. {later}"


@lru_cache(maxsize=1)
def template_xlsx():
    """The sample list as an Excel file. Its Version column is set to Text, so Excel keeps "10.10" as it is typed."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    book = Workbook()
    sheet = book.active
    sheet.title = "My systems"
    sheet.append(csv_import.FRIENDLY)
    for row in csv_import.TEMPLATE_ROWS:
        sheet.append([int(cell) if cell.isdigit() else cell or None for cell in row])
    for index, name in enumerate(csv_import.FRIENDLY, start=1):
        cell = sheet.cell(1, index)
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = max(14, len(name) + 2)
    version = sheet.cell(1, csv_import.COLUMNS.index("version") + 1).column_letter
    sheet.column_dimensions[version].number_format = "@"
    for number in range(2, 502):
        sheet[f"{version}{number}"].number_format = "@"
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
