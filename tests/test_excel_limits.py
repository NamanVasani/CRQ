"""Small crafted Excel files must not use up memory or time, and a normal workbook must still work.

`crafted()` is also used to measure memory and time outside pytest."""
import csv
import io
import json
import threading
import time
import tracemalloc
import zipfile
from unittest.mock import patch

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import app.api.inventory as inventory_api
from app.inventory import csv_import, excel, upload
from tests.fake_request import OWNER
from tests.test_csv1_upload import start, wait
from tests.test_excel_upload import HEAD, book, error, preview, raw

MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ROW = "".join(f'<c r="{c}1" t="inlineStr"><is><t>{h}</t></is></c>' for c, h in zip("ABCDE", HEAD))
GOOD = f'<row r="1">{ROW}</row><row r="2"><c r="A2" t="inlineStr"><is><t>Shop</t></is></c></row>'


def made(sheets, texts="", styles="", after="", same_part=0, method=zipfile.ZIP_DEFLATED):
    """A workbook written by hand. sheets: the rows of each sheet; same_part: that many more sheets that point to the first."""
    count = len(sheets) + same_part
    parts = {"[Content_Types].xml": "<Types/>",
             "xl/workbook.xml": f'<workbook {MAIN} xmlns:r="{OFFICE}"><sheets>' + "".join(f'<sheet name="S{n}" sheetId="{n + 1}" r:id="r{n}"/>' for n in range(count)) + "</sheets></workbook>",
             "xl/_rels/workbook.xml.rels": "<Relationships>" + "".join(
                 f'<Relationship Id="r{n}" Type="{OFFICE}/worksheet" Target="worksheets/sheet{n if n < len(sheets) else 0}.xml"/>' for n in range(count))
             + f'<Relationship Id="t" Type="{OFFICE}/sharedStrings" Target="sharedStrings.xml"/><Relationship Id="s" Type="{OFFICE}/styles" Target="styles.xml"/></Relationships>',
             "xl/sharedStrings.xml": f"<sst {MAIN}>{texts}</sst>", "xl/styles.xml": f"<styleSheet {MAIN}>{styles}</styleSheet>",
             **{f"xl/worksheets/sheet{n}.xml": f"<worksheet {MAIN}><sheetData>{rows}</sheetData>{after}</worksheet>" for n, rows in enumerate(sheets)}}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as archive:
        for name, body in parts.items():
            archive.writestr(name, body)
    return out.getvalue()


def pointing(rows, columns=5):
    return "".join(f'<row r="{n}">' + '<c t="s"><v>0</v></c>' * columns + "</row>" for n in range(2, rows + 2))


CRAFTED = {
    "51 sheets": lambda: made([""] * 51),
    "40 sheets that are one 10 MB part": lambda: made(['<row r="99"/>' * 800_000], same_part=39),
    "300,000 empty rows": lambda: made([GOOD + "<row/>" * 300_000]),
    "the same row 300,000 times": lambda: made([GOOD + '<row r="2"/>' * 300_000]),
    "one row with 600,000 cells": lambda: made([GOOD + "<row>" + "<c/>" * 600_000 + "</row>"]),
    "one 32,767 letter text in 25,000 cells": lambda: made([GOOD + pointing(5_000)], texts=f"<si><t>{'a' * 32_767}</t></si>"),
    "one 15 MB text in every cell": lambda: made([GOOD + pointing(5_000)], texts=f"<si><t>{'a ' * 7_500_000}</t></si>"),
    "600,000 empty texts": lambda: made([GOOD], texts="<si/>" * 600_000),
    "100,000 styles": lambda: made([GOOD], styles="<cellXfs>" + "<xf/>" * 100_000 + "</cellXfs>"),
    "30,000 merged ranges": lambda: made([GOOD], after="<mergeCells>" + '<mergeCell ref="A2:A1048576"/>' * 30_000 + "</mergeCells>"),
    "1,000 merged ranges over every row": lambda: made([f'<row r="1">{ROW}</row>' + pointing(4_000)], texts="<si><t>x</t></si>",
                                                       after="<mergeCells>" + '<mergeCell ref="A2:A1048576"/>' * 1_000 + "</mergeCells>"),
    "another zip method": lambda: made([GOOD], method=zipfile.ZIP_BZIP2),
}


def measured(content):
    """(seconds, peak MB that Python used) for finding out what the file is and reading it."""
    began = time.time()
    tracemalloc.start()
    kind, problem = excel.kind_of(content)
    sheet, problem = excel.read(content) if kind == "excel" else (None, problem)
    peak = tracemalloc.get_traced_memory()[1] / 1e6
    tracemalloc.stop()
    return time.time() - began, peak, sheet, problem


@pytest.mark.parametrize("name", CRAFTED)
def test_crafted_files_are_refused_cheaply(name):
    content = CRAFTED[name]()
    assert len(content) < csv_import.MAX_BYTES   # it would pass the file size limit
    seconds, peak, sheet, problem = measured(content)
    assert sheet is None and problem in (excel.TOO_BIG, excel.MANY_SHEETS, excel.BROKEN), problem
    assert peak < 80 and seconds < 20, (peak, seconds)   # with the (slow) memory measurement on


def test_looking_for_the_column_names_stops_after_the_top_of_each_sheet(monkeypatch):
    """Rows that all say r="1" do not keep the search going; 50 sheets with a long tail cost only their tops."""
    content = made(['<row r="1"/>' * 20_000] * 49 + [GOOD])
    read = []
    monkeypatch.setattr(excel._Work, "spend", lambda self, what, amount=1, real=excel._Work.spend: (read.append((what, amount)), real(self, what, amount)))
    sheet, problem = excel.read(content)
    assert not problem and len(sheet.rows) == 1
    assert sum(n for what, n in read if what == "rows") <= 50 * (excel.HEADER_ROWS + 1) + 2
    assert sum(n for what, n in read if what == "bytes") < 50 * excel.CHUNK + 20_000


def test_all_sheets_share_one_budget(monkeypatch):
    monkeypatch.setattr(excel, "MAX_ROW_TAGS", 100)
    assert excel.read(made(["<row/>" * 20] * 4 + [GOOD]))[1] is None
    assert excel.read(made(["<row/>" * 20] * 6 + [GOOD]))[1] == excel.TOO_BIG


def test_a_long_shared_text_is_cut_once_and_shared():
    sheet, problem = excel.read(made([GOOD + pointing(300, 2)], texts=f"<si><t>{'long ' * 6_000}</t></si>"))
    cells = [text for _, row in sheet.rows[1:] for text in row]
    assert not problem and len(cells[0]) == excel.CELL_TEXT and len({id(text) for text in cells}) == 1


def test_the_same_part_twice_in_the_zip():
    out = io.BytesIO(made([GOOD]))
    with pytest.warns(UserWarning), zipfile.ZipFile(out, "a") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
    assert excel.kind_of(out.getvalue()) == (None, excel.BROKEN)


SLOW = [GOOD + '<row r="3"/>' * 150_000]


def test_cancel_and_the_time_limit_stop_the_reading(stored_db, monkeypatch):
    calls = []

    def stop():
        calls.append(1)
        if len(calls) > 3:
            raise upload.Cancelled()
    with pytest.raises(upload.Cancelled):
        excel.read(made(SLOW), stop)
    assert len(calls) == 4
    monkeypatch.setattr(upload, "READ_LIMIT", -1)
    assert "takes too long" in error(made([GOOD]))
    assert not any(job["working"] for job in upload._jobs.values())


def test_two_uploads_at_a_time_for_one_business(stored_db, monkeypatch):
    go, real = threading.Event(), excel.read
    monkeypatch.setattr(excel, "read", lambda content, tick: (go.wait(20), real(content, tick))[1])
    monkeypatch.setattr(upload, "_jobs", {})
    content = raw(book([HEAD, ["Shop", "high", "yes", "WordPress", "6.4.2"]]))
    first, second = start(content, "a.xlsx"), start(content, "b.xlsx")
    status, answer = start(content, "c.xlsx")
    assert (first[0], second[0], status) == (202, 202, 429) and "other upload" in answer["error"]
    inventory_api.upload_cancel(OWNER, second[1]["id"])
    go.set()
    assert wait(first[1]["id"])["state"] == "preview" and wait(second[1]["id"], ("cancelled",))["state"] == "cancelled"
    deadline = time.time() + 5
    while any(job["working"] for job in upload._jobs.values()) and time.time() < deadline:
        time.sleep(0.01)
    assert start(content, "c.xlsx")[0] == 202


def normal():
    """500 systems, with a cover sheet, prices with dates and colours, and an old list."""
    workbook = book([["Evergreen Infotech"], ["List of December 2026"]], "Cover")
    sheet = workbook.create_sheet("Software")
    sheet.append(HEAD + ["Bought on", "Notes"])
    from datetime import datetime
    for n in range(500):
        sheet.append([f"Computer {n}", "high", "no", "WordPress", "6.4.2", datetime(2025, 1, 1 + n % 28), f"Desk {n}, " + "a longer note " * 10])
        sheet.cell(n + 2, 6).number_format = "dd/mm/yyyy"
    for name in ("Prices", "2025", "2024"):
        other = workbook.create_sheet(name)
        for n in range(500):
            other.append([n, n * 1.5, "text " * 5])
    return raw(workbook)


def test_a_normal_workbook_with_several_sheets_works(stored_db):
    content = normal()
    seconds, peak, sheet, problem = measured(content)
    assert not problem and len(sheet.rows) == 500 and peak < 20 and seconds < 5, (peak, seconds)
    job = preview(content)
    assert job["preview"]["totals"]["systems"] == 500 and not any(s["problems"] or s["warnings"] for s in job["preview"]["systems"])


# ---------- text can only be added through the budget ----------
def crafted_mix(texts, sheets, merges, repeat):
    """Shared texts, rows that point to them (some said twice), several sheets, and cells merged over many rows."""
    def rows(n, columns):
        return f'<row r="1">{ROW}</row>' + "".join(
            f'<row r="{r}">' + "".join(f'<c r="{"ABCDE"[c]}{r}" t="s"><v>{(r + c) % len(texts)}</v></c>' for c in range(columns)) + "</row>"
            for r in range(2, n + 2) for _ in range(repeat))
    return made([rows(n, columns) for n, columns in sheets], texts="".join(f"<si><t>{t}</t></si>" for t in texts),
                after="<mergeCells>" + "".join(f'<mergeCell ref="{c}2:{c}{last}"/>' for c, last in merges) + "</mergeCells>")


MIX = dict(texts=st.lists(st.sampled_from(["x", "high", "yes", "WordPress", "w " * 90, "long" * 300, "ü" * 199, '"' * 200]), min_size=1, max_size=5),
           sheets=st.lists(st.tuples(st.integers(0, 60), st.integers(1, 5)), min_size=1, max_size=4),
           merges=st.lists(st.tuples(st.sampled_from("ABCDE"), st.integers(3, 80)), max_size=5), repeat=st.integers(1, 3))


@settings(max_examples=150, deadline=None)
@given(**MIX)
def test_kept_text_never_passes_the_limit(texts, sheets, merges, repeat):
    limit = 8_000
    with patch.object(excel, "MAX_KEPT", limit):
        sheet, problem = excel.read(crafted_mix(texts, sheets, merges, repeat))
    if sheet:
        assert len("".join(sheet.header)) + sum(len(text) for _, row in sheet.rows for text in row) <= limit
    else:
        assert problem == excel.TOO_BIG


def read_job(content, name):
    return wait(start(content, name)[1]["id"])


@pytest.mark.parametrize("name", ["list.xlsx", "list.csv"])
def test_the_preview_never_passes_the_limit(stored_db, monkeypatch, name):
    limit = 30_000
    monkeypatch.setattr(upload, "MAX_PREVIEW", limit)
    monkeypatch.setattr(upload, "_jobs", {})
    seen = set()

    @settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(**MIX)
    def check(texts, sheets, merges, repeat):
        if name.endswith("csv"):
            columns = max(columns for _, columns in sheets)
            lines = [HEAD] + [[texts[(r + c) % len(texts)] for c in range(columns)] for r in range(sheets[0][0])]
            out = io.StringIO()
            csv.writer(out).writerows(lines)
            content = out.getvalue().encode()
        else:
            content = crafted_mix(texts, sheets, merges, repeat)
        job = read_job(content, name)
        seen.add(job["state"])
        if job["state"] == "preview":
            assert len(json.dumps(job["preview"]["systems"])) + len(json.dumps(job["preview"]["notes"])) <= limit + 1_000
        else:
            assert job["preview"] is None and ("too long together" in job["error"] or "no systems under it" in job["error"])
    check()
    assert seen == {"preview", "error"}   # both sides of the limit were tried
    assert len(upload._jobs) <= upload.MAX_RECENT


def test_a_merged_long_text_is_counted_for_every_row_it_fills():
    rows = f'<row r="1">{ROW}</row>' + '<row r="2"><c r="A2" t="s"><v>0</v></c><c r="B2" t="s"><v>1</v></c></row>' + "".join(
        f'<row r="{r}"><c r="B{r}" t="s"><v>1</v></c></row>' for r in range(3, 5_003))
    content = made([rows], texts=f"<si><t>{'n' * 1_000}</t></si><si><t>x</t></si>", after='<mergeCells><mergeCell ref="A2:A5002"/></mergeCells>')
    with patch.object(excel, "MAX_KEPT", 4_000_000):   # 5,000 rows of 1,000 letters
        assert excel.read(content) == (None, excel.TOO_BIG)


def test_a_cell_cannot_be_set_without_being_counted():
    row = excel._Row(excel._Work(lambda: None))
    for change in (lambda: row.update({1: "x"}), lambda: row.setdefault(1, "x"), lambda: row.__ior__({1: "x"})):
        with pytest.raises(TypeError):
            change()


@pytest.mark.parametrize("kind", ["xlsx", "csv"])
def test_long_values_are_cut_before_the_preview(stored_db, kind):
    long = "z" * 20_000
    rows = [HEAD, [long, long, long, long, long]]
    content = raw(book(rows)) if kind == "xlsx" else "\r\n".join(",".join(r) for r in rows).encode()
    job = read_job(content, f"list.{kind}")
    system = job["preview"]["systems"][0]
    assert len(json.dumps(job["preview"])) < 4_000 and len(system["name"]) == 201
    assert sum("too long" in p or "longer than 200" in p for p in system["problems"]) >= 3   # and it says why it cannot be saved


def test_a_csv_with_very_many_columns(stored_db):
    header = ",".join(HEAD + [f"extra {n}" for n in range(5_000)])
    job = read_job(f"{header}\r\nShop,high,yes,WordPress,6.4.2\r\n".encode(), "list.csv")
    assert job["state"] == "preview", job["error"]
    assert len(job["preview"]["notes"]) < 210 and "first 200 columns" in job["preview"]["notes"][0]


def test_five_thousand_normal_systems_still_fit(stored_db):
    content = raw(book([HEAD] + [[f"Computer number {n} in the office", "high", "no", "WordPress", "6.4.2"] for n in range(5_000)]))
    job = read_job(content, "list.xlsx")
    assert job["preview"]["totals"]["systems"] == 5_000
    assert len(json.dumps(job["preview"])) < upload.MAX_PREVIEW / 2
