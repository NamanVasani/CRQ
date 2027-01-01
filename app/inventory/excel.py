"""Excel (.xlsx) lists for the same upload as CSV (app/inventory/upload.py): find the sheet and its header row, and give back
plain text cells. Nothing in the file is ever run: formulas are not calculated (only the result Excel saved is read), macros
are refused, links to other files are not followed.

Library: openpyxl (free, MIT), with defusedxml so a file cannot use XML entities (openpyxl uses it by itself when installed).
Limits: the same file size and row limits as CSV, MAX_UNPACKED bytes when unpacked (a "zip bomb" is refused before anything
is unpacked; Python never unpacks more than the size written in the file), MAX_PARTS parts, MAX_COLUMNS columns.

Versions. Excel turns "10.10" into the number 10.1 and can turn "7.4" into a date, and the file does not keep what was typed.
So each version that was not saved as text is reported in Sheet.doubts, and version_doubt() decides:
- a date, yes/no or an error is never a version;
- a whole number (11, 2019) is;
- a decimal number only when it is a real release of that program and no other release would look the same in Excel.
Otherwise the version stays empty ("Version needed") with a warning on that row. It is never guessed.
"""
import io
import logging
import re
import zipfile
from datetime import date, datetime
from functools import lru_cache

from app.config import LOGGER_NAME
from app.inventory import csv_import

log = logging.getLogger(LOGGER_NAME)

MAX_UNPACKED = 20_000_000
MAX_PARTS = 1_000
MAX_COLUMNS = 200
MAX_MERGE_CELLS = 100_000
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


def _parser_class():
    from openpyxl.worksheet._reader import MERGE_TAG, ROW_TAG, WorkSheetParser
    from openpyxl.worksheet.merge import MergeCells
    from openpyxl.xml.constants import SHEET_MAIN_NS
    from openpyxl.xml.functions import iterparse
    formula, value = f"{{{SHEET_MAIN_NS}}}f", f"{{{SHEET_MAIN_NS}}}v"

    class Parser(WorkSheetParser):
        """openpyxl's own cell reader, without the parts a list does not need (rules, links, drawings, printing)."""
        def parse(self):
            for _, element in iterparse(self.source):
                if element.tag == ROW_TAG:
                    row = self.parse_row(element)
                    element.clear()
                    yield row
                elif element.tag == MERGE_TAG:
                    self.merged_cells = MergeCells.from_tree(element)

        def parse_cell(self, element):
            cell = super().parse_cell(element)
            cell["no_result"] = element.find(formula) is not None and not element.findtext(value)
            return cell
    return Parser


def _plain(number):
    """11.0 → "11", 10.1 → "10.1" (what Excel shows), never "1e+07"."""
    return str(int(number)) if float(number).is_integer() else format(number, ".15g") if 1e-4 < abs(number) < 1e15 else repr(number)


def _text(cell, odd_format):
    """(text, doubt) of one cell; doubt: None for text."""
    value, kind = cell["value"], cell["data_type"]
    if cell["no_result"]:
        return "", ("no_result", "")
    if value is None:
        return "", None
    if kind == "e":
        return "", ("error", str(value))
    if isinstance(value, bool):
        return ("yes" if value else "no"), ("other", "yes" if value else "no")
    if isinstance(value, (int, float)):
        text = _plain(value)
        return text, ("date" if odd_format(cell["style_id"]) else "number", text)
    if isinstance(value, (datetime, date)):
        text = f"{value.day} {value:%b %Y}"
        return text, ("date", text)
    if not isinstance(value, str):   # a time or a duration
        return str(value), ("date", str(value))
    return " ".join(value.replace("\xa0", " ").split()), None


class _TooManyRows(Exception):
    pass


def _read_sheet(book, sheet, parser_class, only_top=False):
    """Returns ({row: {column: text}}, {(row, column): doubt}, hidden rows, merged ranges, wide). only_top: just the first rows."""
    def odd_format(style_id):   # a number shown in a made-up way ("0\.0"): what is shown is not what is stored
        from openpyxl.styles.numbers import BUILTIN_FORMATS, BUILTIN_FORMATS_MAX_SIZE
        try:
            number = book._cell_styles[style_id].numFmtId
            shown = BUILTIN_FORMATS.get(number) if number < BUILTIN_FORMATS_MAX_SIZE else book._number_formats[number - BUILTIN_FORMATS_MAX_SIZE]
        except IndexError:
            return True
        return bool(re.search(r"[\"\\%/E]", shown or "")) or "." in (shown or "").split(".", 1)[-1]
    rows, doubts, wide = {}, {}, False
    with sheet._get_source() as source:
        parser = parser_class(source, sheet._shared_strings, data_only=True, epoch=book.epoch,
                              date_formats=book._date_formats, timedelta_formats=book._timedelta_formats)
        for number, cells in parser.parse():
            if only_top and number > HEADER_ROWS:
                break
            found = {}
            for cell in cells:
                text, doubt = _text(cell, odd_format)
                if not text and not doubt:
                    continue
                if cell["column"] > MAX_COLUMNS:
                    wide = True
                    continue
                found[cell["column"] - 1] = text
                if doubt:
                    doubts[number, cell["column"] - 1] = doubt
            if found:
                rows[number] = found
                if len(rows) > csv_import.MAX_ROWS + HEADER_ROWS:
                    raise _TooManyRows
        hidden = {int(number) for number, facts in parser.row_dimensions.items() if facts.get("hidden") in ("1", "true")}
        merged = [] if only_top or parser.merged_cells is None else [r.bounds for r in parser.merged_cells.mergeCell]
    return rows, doubts, hidden, merged, wide


def _cells(row):
    return [row.get(index, "") for index in range(max(row, default=-1) + 1)]


def _header_in(rows, least):
    """The first row that holds the column names: at least `least` known ones, with a system or a software name."""
    from app.inventory.upload import plan_columns
    for number in sorted(n for n in rows if n <= HEADER_ROWS):
        used, programs, _ = plan_columns(_cells(rows[number]))
        if ("asset_name" in used or "product" in used) and len(used) + len(programs) >= least:
            return number
    return None


SAME_SYSTEM = ("asset_name", "asset_type", "criticality", "internet_facing", "owner", "loss_low_inr", "loss_likely_inr", "loss_high_inr")


def _fill_merged(rows, doubts, merged, header_row, used):
    """A cell merged over several rows counts for each of them. When the system name is merged, its other answers (type,
    importance…) count for those rows too where they are empty: it is one system."""
    left = MAX_MERGE_CELLS
    name_at = used.get("asset_name")
    for first_column, first_row, _, last_row in merged:
        column, source = first_column - 1, rows.get(first_row)
        if last_row == first_row or first_row <= header_row or not source or not source.get(column):
            continue
        columns = [used[c] for c in SAME_SYSTEM if c in used] if column == name_at else [column]
        for number in range(first_row + 1, min(last_row, max(rows)) + 1):
            left -= 1
            if left < 0:
                return
            row = rows.get(number)
            if not row or not any(row.values()):
                continue
            for index in columns:
                if not row.get(index) and source.get(index):
                    row[index] = source[index]
                    if (first_row, index) in doubts:
                        doubts[number, index] = doubts[first_row, index]


def read(raw):
    """Returns (Sheet, None) or (None, what is wrong and what to do)."""
    import warnings

    from openpyxl import load_workbook
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")   # parts openpyxl does not know; they are not needed for a list
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
            try:
                return _read_book(book)
            finally:
                book.close()
    except _TooManyRows:
        return None, f"The file has more than {csv_import.MAX_ROWS:,} rows, which is the limit. Split it into smaller files."
    except RecursionError:
        return None, BROKEN
    except Exception as problem:   # a damaged or hostile file can fail anywhere inside the library; the content is not logged
        log.info("Excel upload could not be read: %s", type(problem).__name__)
        return None, BROKEN


def _read_book(book):
    from app.inventory.upload import plan_columns
    parser_class = _parser_class()
    sheets = [s for s in book.worksheets if s.sheet_state == "visible" and hasattr(s, "_get_source")]
    tops = [(sheet, _read_sheet(book, sheet, parser_class, only_top=True)[0]) for sheet in sheets]
    chosen = next(((sheet, top, row) for least in (2, 1) for sheet, top in tops if (row := _header_in(top, least))), None)
    if chosen is None:
        written = [(sheet, top) for sheet, top in tops if top]
        if not written:
            return None, EMPTY
        sheet, top = written[0]
        named = ", ".join(f"'{text[:40]}'" for text in _cells(top[min(top)])[:8] if text)
        where = f"any of the {len(sheets)} sheets" if len(sheets) > 1 else f"the sheet '{sheet.title[:60]}'"
        return None, (f"CRQ could not find a system name column or a software name column in {where}. The first filled row says: {named}. "
                      "Call one column 'System name' and one 'Software name' (or start from the sample file), then upload it again.")
    sheet, _, header_row = chosen
    rows, doubts, hidden, merged, wide = _read_sheet(book, sheet, parser_class)
    header = _cells(rows[header_row])
    used, _, _ = plan_columns(header)
    _fill_merged(rows, doubts, merged, header_row, used)
    below = [(number, _cells(row)) for number, row in sorted(rows.items()) if number > header_row and any(row.values())]
    hidden &= {number for number, _ in below}

    notes = []
    others = [s.title[:60] for s in book.worksheets if s is not sheet]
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
