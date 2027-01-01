"""Excel (.xlsx) upload: the same preview, checks and saving as CSV, and nothing Excel changed is ever guessed.

Cases: several sheets, hidden sheets, title and empty rows above the column names, numbers / dates / errors / formulas as
versions, merged cells, hidden rows, Hindi and Gujarati names, updates, .xls, password, macros, renamed and empty files,
too big, zip bombs, XML entities, damaged files, the sample file."""
import io
import zipfile
from datetime import datetime

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.api.inventory as inventory_api
from app.db.models import Asset
from app.inventory import csv_import, excel
from tests.test_csv1_upload import data, org_assets, save, start, wait

HEAD = ["System name", "How important", "Reachable from internet", "Software name", "Version"]


def book(rows, title="Sheet1"):
    made = Workbook()
    made.active.title = title
    for row in rows:
        made.active.append(row)
    return made


def raw(made):
    out = io.BytesIO()
    made.save(out)
    return out.getvalue()


def rezip(content, change=None, extra=None, level=zipfile.ZIP_DEFLATED):
    """The same workbook with a part changed (change(name, bytes) -> bytes) or added."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as old, zipfile.ZipFile(out, "w", level) as new:
        for name in old.namelist():
            new.writestr(name, change(name, old.read(name)) if change else old.read(name))
        for name, body in (extra or {}).items():
            new.writestr(name, body)
    return out.getvalue()


def preview(content, filename="list.xlsx"):
    status, job = start(content if isinstance(content, bytes) else raw(content), filename)
    assert status == 202, job
    job = wait(job["id"])
    assert job["state"] == "preview", job["error"]
    return job


def error(content, filename="list.xlsx"):
    status, job = start(content if isinstance(content, bytes) else raw(content), filename)
    if status != 202:
        return job["error"]
    job = wait(job["id"])
    assert job["state"] == "error", job["preview"]
    return job["error"]


def versions(job):
    return {s["name"]: s["programs"][0]["version"] for s in job["preview"]["systems"]}


def warnings(job):
    return {s["name"]: " ".join(s["warnings"]) for s in job["preview"]["systems"]}


def test_a_plain_list_is_read_and_saved_like_csv(stored_db):
    job = preview(book([HEAD, ["दुकान वेबसाइट", "High", "yes", "WordPress", "6.4.2"], ["દુકાન પીસી", "low", False, "TallyPrime", "4.1"],
                        ["Line\nbreak", "medium", True, "Nginx", "1.28.0"]]))
    assert [s["rows"] for s in job["preview"]["systems"]] == [[2], [3], [4]] and job["preview"]["notes"] == []
    assert save(job["id"])["result"]["saved_systems"] == 3
    assets = org_assets(stored_db)
    assert assets["दुकान वेबसाइट"][:2] == ("high", True) and assets["दुकान वेबसाइट"][3] == [("WordPress", "6.4.2")]
    assert assets["દુકાન પીસી"][:2] == ("low", False) and assets["Line break"][1] is True
    with Session(stored_db) as db:
        assert db.scalar(select(Asset.source).where(Asset.name == "Line break")) == "imported"


def test_a_file_written_the_way_excel_writes_it(stored_db):
    """Shared texts (also with bold parts), cells left out, a date style, a saved error, a total row count that is wrong."""
    words = ["System name", "How important", "Reachable from internet", "Software name", "Version", "high", "no", "PHP", "Dated"]
    shared = "".join(f"<si><t>{w}</t></si>" for w in words) + '<si><r><rPr><b/></rPr><t>Front </t></r><r><t xml:space="preserve">desk</t></r></si>'
    def text(ref, n):
        return f'<c r="{ref}" t="s"><v>{n}</v></c>'
    def row(n, *cells):
        return f'<row r="{n}" spans="1:5">{"".join(cells)}</row>'
    facts = lambda n: (text(f"B{n}", 5), text(f"C{n}", 6), text(f"D{n}", 7))   # noqa: E731
    main = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet {main}><dimension ref="A1"/><sheetData>'
             + row(1, *(text(f"{c}1", i) for i, c in enumerate("ABCDE"))) + row(2, text("A2", 9), *facts(2), '<c r="E2"><v>8.1999999999999993</v></c>')
             + row(4, text("A4", 8), *facts(4), '<c r="E4" s="1"><v>46119</v></c>') + '</sheetData></worksheet>')
    styles = (f'<styleSheet {main}><fonts count="1"><font/></fonts><fills count="1"><fill><patternFill patternType="none"/></fill></fills><borders count="1"><border/></borders>'
              '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="16" applyNumberFormat="1"/></cellXfs></styleSheet>')
    package = "http://schemas.openxmlformats.org/package/2006"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{package}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{kind}.worksheet+xml"/>'
                               f'<Override PartName="/xl/styles.xml" ContentType="{kind}.styles+xml"/><Override PartName="/xl/sharedStrings.xml" ContentType="{kind}.sharedStrings+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{package}/relationships"><Relationship Id="rId1" Type="{office}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook {main} xmlns:r="{office}"><sheets><sheet name="List" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{package}/relationships"><Relationship Id="rId1" Type="{office}/worksheet" Target="worksheets/sheet1.xml"/>'
                                      f'<Relationship Id="rId2" Type="{office}/styles" Target="styles.xml"/><Relationship Id="rId3" Type="{office}/sharedStrings" Target="sharedStrings.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet, "xl/styles.xml": styles, "xl/sharedStrings.xml": f'<sst {main}>{shared}</sst>'}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in parts.items():
            archive.writestr(name, body)
    job = preview(out.getvalue())
    assert versions(job) == {"Front desk": "8.2", "Dated": None} and [s["rows"] for s in job["preview"]["systems"]] == [[2], [4]]
    assert "7 Apr 2026" in warnings(job)["Dated"]


def test_title_rows_empty_rows_and_the_right_sheet(stored_db):
    made = book([["Evergreen Infotech"], ["Made in December 2026", None, 2026]], "Read me")
    sheet = made.create_sheet("Software")
    for row in ([], ["Our list"], [], HEAD, [], ["Shop", "high", "yes", "WordPress", "6.4.2"], [], ["Till", "low", "no", "TallyPrime", "4.1"]):
        sheet.append(row)
    made.create_sheet("Old list").append(HEAD)
    job = preview(made)
    assert [(s["name"], s["rows"]) for s in job["preview"]["systems"]] == [("Shop", [6]), ("Till", [8])]   # Excel's own row numbers
    notes = " ".join(job["preview"]["notes"])
    assert "3 sheets. CRQ read only 'Software', not: 'Read me', 'Old list'." in notes and "column names are on row 4" in notes


def test_a_hidden_sheet_is_not_used(stored_db):
    made = book([HEAD, ["Secret", "high", "yes", "WordPress", "6.4.2"]], "Hidden")
    made.active.sheet_state = "hidden"
    made.create_sheet("Mine").append(HEAD)
    made["Mine"].append(["Shop", "high", "yes", "WordPress", "6.4.2"])
    made.active = 1
    job = preview(made)
    assert [s["name"] for s in job["preview"]["systems"]] == ["Shop"] and "'Hidden'" in " ".join(job["preview"]["notes"])


def test_versions_are_never_guessed(stored_db):
    job = preview(book([HEAD,
                        ["MariaDB box", "high", "no", "MariaDB", 10.1],              # 10.1 or 10.10: both are real
                        ["Dated", "high", "no", "PHP", datetime(2026, 4, 7)],        # "7.4" typed
                        ["PHP box", "high", "no", "PHP", 8.2],                       # only 8.2 is real
                        ["Windows", "high", "no", "Windows Server", 2019],
                        ["Own app", "high", "no", "Our billing app", 3.2],           # unknown to CRQ
                        ["Yes", "high", "no", "PHP", True], ["Error", "high", "no", "PHP", "#N/A"],
                        ["Typed", "high", "no", "MariaDB", "10.10"], ["Minus", "high", "no", "PHP", -5]]))
    found, said = versions(job), warnings(job)
    assert {k: v for k, v in found.items() if v} == {"PHP box": "8.2", "Windows": "2019", "Typed": "10.10"}
    assert "number 10.1, but it may have been 10.10" in said["MariaDB box"] and "7 Apr 2026" in said["Dated"]
    assert all(said[name] for name in ("Own app", "Yes", "Error", "Minus")) and not any(said[n] for n in ("PHP box", "Windows", "Typed"))
    assert all(not s["problems"] for s in job["preview"]["systems"])   # a warning does not stop saving
    save(job["id"])
    assert org_assets(stored_db)["MariaDB box"][3] == [("MariaDB", None)]   # "Version needed"


@pytest.mark.parametrize("text, releases, sure", [
    ("10.1", ("10.1", "10.10"), False), ("10.1", ("10.1.5", "10.10.3"), False), ("8.2", ("8.2", "8.5"), True), ("8.2", ("8.2.1", "8.5"), True),
    ("8.2", ("8.3",), False), ("18.1", ("18.1", "18.3"), False), ("16.4", ("16.4", "17.1"), True), ("2.3", (), False), ("2.3", ("2.3", "2.300"), False)])
def test_when_a_decimal_number_is_surely_the_version(text, releases, sure):
    assert excel.sure_of(text, releases) is sure


def test_a_number_shown_in_a_made_up_way_is_not_trusted(stored_db):
    made = book([HEAD, ["Odd", "high", "no", "Windows Server", 2019]])
    made.active["E2"].number_format = '0"."0'   # Excel shows 201.9
    job = preview(made)
    assert versions(job) == {"Odd": None} and warnings(job)["Odd"]


def test_an_unsure_version_with_one_version_column_for_app_and_server(stored_db):
    job = preview(book([["System", "How important", "Internet", "Software", "Version", "Web server"],
                        ["A", "high", "yes", "WordPress", 2.4, "Apache HTTP Server"], ["B", "high", "yes", "WordPress", "2.4.58", "Apache HTTP Server"]]))
    first, second = job["preview"]["systems"]
    assert [p["version"] for p in first["programs"]] == [None, None] and first["warnings"]
    assert [p["version"] for p in second["programs"]] == [None, "2.4.58"]


def test_formulas_only_their_saved_result(stored_db):
    made = book([HEAD, ["Saved", "high", "no", "PHP", "=CONCATENATE(8,\".2.1\")"], ["Not saved", "high", "no", "PHP", "=A1"]])
    content = rezip(raw(made), lambda name, body: body.replace(b'.2.1")</f><v></v>', b'.2.1")</f><v>8.2.1</v>').replace(b'.2.1")</f><v />', b'.2.1")</f><v>8.2.1</v>')
                    .replace(b'<c r="E2">', b'<c r="E2" t="str">') if name.endswith("sheet1.xml") else body)
    job = preview(content)
    assert versions(job) == {"Saved": "8.2.1", "Not saved": None}
    assert "formula" in warnings(job)["Not saved"] and "Row 3 has a formula without a saved result" in " ".join(job["preview"]["notes"])


def test_merged_cells(stored_db):
    made = book([["Our systems"], HEAD, ["Office server", "high", "yes", "WordPress", "6.4.2"], [None, None, None, "Nginx", "1.28.0"],
                 [None, None, None, "MySQL", "8.4.1"], ["Till", "low", "no", "TallyPrime", "4.1"], [None] * 5])
    made.active.merge_cells("A1:E1")
    made.active.merge_cells("A3:A5")     # only the name is merged: importance and internet count for the whole system
    made.active.merge_cells("A6:A7")     # the second row of this one is empty: no extra program
    job = preview(made)
    office, till = job["preview"]["systems"]
    assert office["rows"] == [3, 4, 5] and not office["problems"] and len(office["programs"]) == 3
    assert till["rows"] == [6]


def test_hidden_rows_are_not_ticked(stored_db):
    made = book([HEAD, ["Shop", "high", "yes", "WordPress", "6.4.2"], ["Old till", "low", "no", "TallyPrime", "4.1"],
                 ["Shop", "low", "no", "Nginx", "1.28.0"]])
    made.active.row_dimensions[3].hidden = made.active.row_dimensions[4].hidden = True
    job = preview(made)
    shop, till, again = job["preview"]["systems"]
    assert (shop["skip"], till["skip"], again["skip"]) == (False, True, True) and len(shop["programs"]) == 1
    assert "hidden in Excel" in till["warnings"][0] and "2 rows are hidden in Excel (row 3, 4)" in " ".join(job["preview"]["notes"])
    assert "is also on row 2" in again["problems"][0]
    done = save(job["id"], {till["key"]: {"skip": False}})
    assert done["result"]["saved_systems"] == 2 and {"Shop", "Old till"} <= set(org_assets(stored_db))


def test_update_keeps_a_good_version_when_excel_lost_it(stored_db):
    job = preview(book([HEAD, ["DB box", "high", "no", "MariaDB", "10.10.3"]]))
    save(job["id"])
    job = preview(book([HEAD, ["DB box", "low", "no", "MariaDB", 10.1]]))
    assert job["preview"]["systems"][0]["existing"]
    data(inventory_api.upload_save(inventory_owner(), job["id"], {"update_existing": True}))
    assert wait(job["id"], ("done", "error"))["result"]["updated_systems"] == 1
    assert org_assets(stored_db)["DB box"][0] == "low" and org_assets(stored_db)["DB box"][3] == [("MariaDB", "10.10.3")]


def inventory_owner():
    from tests.fake_request import OWNER
    return OWNER


OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600


@pytest.mark.parametrize("content, filename, words", [
    (OLE, "old.xls", "old Excel file (.xls)"), (OLE, "renamed.xlsx", "old Excel file (.xls)"),
    (OLE + "EncryptedPackage".encode("utf-16-le"), "locked.xlsx", "password"),
    (b"%PDF-1.7 \x00", "list.xlsx", "PDF"), (b"%PDF-1.7 \x00", "list.pdf", "save it as Excel (.xlsx) or CSV"),
    (b"<html><table><tr><td>System</td></tr></table></html>", "list.xls", "web page"),
    (b"", "empty.xlsx", "empty"), (b"PK\x03\x04 broken", "broken.xlsx", "damaged"), (b"\x89PNG\x00\x01", "photo.xlsx", "not a CSV or Excel"),
    (b"x", "list.docx", "Excel (.xlsx) and CSV")])
def test_files_that_cannot_be_read_say_what_to_do(stored_db, content, filename, words):
    assert words in error(content, filename)


def test_other_zip_files(stored_db):
    def made(names):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as archive:
            for name in names:
                archive.writestr(name, "x")
        return out.getvalue()
    assert "not an Excel list" in error(made(["word/document.xml"]))
    assert "OpenDocument" in error(made(["mimetype", "content.xml"]))
    assert ".xlsb" in error(made(["xl/workbook.bin"]))
    assert "macros" in error(rezip(raw(book([HEAD])), extra={"xl/vbaProject.bin": b"x"}), "list.xlsm")
    assert "damaged" in error(made(["xl/workbook.xml"]))


def test_renamed_files_are_read_by_what_they_are(stored_db):
    good = book([HEAD, ["Shop", "high", "yes", "WordPress", "6.4.2"]])
    assert versions(preview(good, "list.csv")) == {"Shop": "6.4.2"}
    assert versions(preview(good, "list.xls")) == {"Shop": "6.4.2"}
    assert versions(preview(b"System,How important,Internet,Software,Version\r\nShop,high,yes,WordPress,6.4.2\r\n", "list.xlsx")) == {"Shop": "6.4.2"}


def test_empty_and_unknown_lists(stored_db):
    assert "empty" in error(Workbook())
    assert "no systems under it" in error(book([HEAD]))
    said = error(book([["colour", "size"], ["red", "big"]]))
    assert "could not find a system name column" in said and "'colour', 'size'" in said


def test_size_limits_and_zip_bombs(stored_db, monkeypatch):
    content = raw(book([HEAD, ["Shop", "high", "yes", "WordPress", "6.4.2"]]))
    bomb = rezip(content, extra={"xl/media/a.xml": b"0" * (excel.MAX_UNPACKED + 1)})
    assert len(bomb) < 100_000 and "too big" in error(bomb)
    assert "too big" in error(rezip(content, extra={f"xl/p{n}.xml": b"" for n in range(excel.MAX_PARTS + 1)}))
    # a bomb that lies about its size: Python stops at the size that is written in the file
    honest = zipfile.ZipFile(io.BytesIO(rezip(content, lambda n, b: b" " * 5_000_000 + b if n.endswith("sheet1.xml") else b)))
    size = honest.getinfo("xl/worksheets/sheet1.xml").file_size
    lying = honest.fp.getvalue().replace(size.to_bytes(4, "little"), (1000).to_bytes(4, "little"))
    assert "damaged" in error(lying)
    monkeypatch.setattr(csv_import, "MAX_ROWS", 20)
    many = book([HEAD] + [[f"S{n}", "high", "yes", "WordPress", "6.4.2"] for n in range(21)])
    assert "the limit is 20" in error(many)
    many = book([HEAD] + [[f"S{n}", "high", "yes", "WordPress", "6.4.2"] for n in range(90)])
    assert "more than 20 rows" in error(many)


def test_xml_entities_are_refused(stored_db):
    from openpyxl.xml import DEFUSEDXML
    assert DEFUSEDXML
    evil = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]>'

    def change(name, body):
        return evil + body.split(b"?>", 1)[-1].replace(b"Shop", b"&a;") if name.endswith("sheet1.xml") else body
    said = error(rezip(raw(book([HEAD, ["Shop", "high", "yes", "WordPress", "6.4.2"]])), change))
    assert "could not read" in said and "root" not in said


def test_links_to_other_files_and_formula_text_stay_harmless(stored_db):
    from app.services.exports import safe_cell
    made = book([HEAD, ["placeholder", "high", "yes", "WordPress", "6.4.2"]])
    made.active["A2"].value = "=cmd|' /C calc'!A0"
    made.active["A2"].data_type = "s"   # text that looks like a formula
    job = preview(made)
    name = job["preview"]["systems"][0]["name"]
    assert name == "=cmd|' /C calc'!A0" and safe_cell(name).startswith("'")


def test_the_sample_file_works_and_keeps_versions_as_text(stored_db):
    response = inventory_api.excel_template()
    assert response.media_type.endswith("spreadsheetml.sheet") and "crq-inventory-template.xlsx" in response.headers["content-disposition"]
    job = preview(response.body, "crq-inventory-template.xlsx")
    assert [(s["name"], len(s["programs"])) for s in job["preview"]["systems"]] == [("Office website", 2), ("Accounts PC", 1)]
    assert not any(s["problems"] or s["warnings"] for s in job["preview"]["systems"])
    sheet = load_workbook(io.BytesIO(response.body)).active
    column = [c.value for c in sheet[1]].index("Version") + 1
    assert all(sheet.cell(n, column).number_format == "@" for n in (2, 5, 400))
