"""S2-T2: CSV import with a template, row-level errors and warnings, all-or-nothing saving."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Asset
import app.api.inventory as inventory_api
from app.inventory import csv_import

HEADER = ",".join(csv_import.COLUMNS)


def csv_file(*rows):
    return ("\r\n".join([HEADER, *rows]) + "\r\n").encode()


from tests.fake_request import OWNER  # noqa: E402


class FakeRequest:
    """Stands in for the browser's upload: the file arrives in 64 KB pieces, like a real request."""
    def __init__(self, body):
        self.body = body
        self.state = OWNER.state   # S7-T2: the owner of organisation 1

    async def stream(self):
        for start in range(0, len(self.body), 65_536):
            yield self.body[start:start + 65_536]


def post(client, body, filename="inventory.csv"):
    response = asyncio.run(inventory_api.import_inventory(FakeRequest(body), filename))
    return SimpleNamespace(status_code=response.status_code, json=lambda: json.loads(response.body))


def asset_count(engine):
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(Asset))


@pytest.fixture
def client(stored_db):
    return None   # routes are called directly, as in test_health.py (no network, no live loop)


def test_csv_template_downloads_and_imports_cleanly(client, stored_db):
    template = inventory_api.csv_template()
    assert template.status_code == 200 and template.media_type.startswith("text/csv")
    assert template.body.decode().splitlines()[0] == ",".join(csv_import.FRIENDLY)   # R1-C: plain column names
    result = post(client, template.body).json()
    assert result["ok"] and result["imported_assets"] == 2 and result["imported_software"] == 3
    # TallyPrime has no version in the template: a warning, not an error.
    assert result["warnings"] == [{"row": 4, "message": 'version of TallyPrime is missing (saved; add it later so CRQ can check it for known security holes)',
                                   "text": 'Row 4: version of TallyPrime is missing (saved; add it later so CRQ can check it for known security holes)'}]
    assert asset_count(stored_db) == 13
    with Session(stored_db) as db:
        website = db.scalar(select(Asset).where(Asset.name == "Office website"))
        assert website.source == "imported" and website.owner == "Priya"
        assert (website.loss_low_inr, website.loss_likely_inr, website.loss_high_inr) == (200_000, 500_000, 2_000_000)
        assert [s.product for s in website.software] == ["WordPress", "HTTP Server"]


def test_csv_good_file_with_indian_number_format(client, stored_db):
    body = csv_file('Billing server,server,Critical,Yes,,"₹5,00,000","12,00,000","50,00,000",Microsoft,SQL Server,2019')
    result = post(client, body).json()
    assert result["ok"] and result["warnings"] == []
    with Session(stored_db) as db:
        row = db.scalar(select(Asset).where(Asset.name == "Billing server"))
        assert (row.loss_low_inr, row.loss_likely_inr, row.loss_high_inr) == (500_000, 1_200_000, 5_000_000)
        assert row.criticality_tier == "critical" and row.internet_facing is True
        assert row.ale > 0   # risk is recalculated right after the import


def test_csv_any_error_saves_nothing(client, stored_db):
    body = csv_file(
        "Good one,server,high,no,,1,2,3,,Ubuntu,22.04",
        "Bad one,server,high,no,,500000,600000,200000,,Ubuntu,22.04",
        "Good one,server,high,no,,1,2,3,,Ubuntu,22.04",
        "Half,server,high,no,,100,,,,Ubuntu,22.04",
        ",server,urgent,maybe,,,,,,X,1",
        "Other,server,high,no,,1,2,3,,,",
    )
    response = post(client, body)
    result = response.json()
    assert response.status_code == 422 and not result["ok"] and result["imported_assets"] == 0
    messages = [(e["row"], e["message"]) for e in result["errors"]]
    assert (3, "'Loss if hit – low ₹' (5,00,000) is bigger than 'Loss if hit – high ₹' (2,00,000)") in messages
    assert (4, "duplicate of row 2") in messages
    assert (5, "give all three loss amounts (low, likely, high) or none") in messages
    assert (6, "'System name' is missing") in messages
    assert any(row == 6 and "'How important' must be one of" in m for row, m in messages)
    assert any(row == 6 and "'Reachable from internet' must be yes or no" in m for row, m in messages)
    assert asset_count(stored_db) == 11    # all or nothing


def test_csv_missing_loss_and_no_software_are_warnings_only(client, stored_db):
    result = post(client, csv_file("Printer,printer,medium,no,,,,,,,")).json()
    assert result["ok"] and result["imported_software"] == 0
    assert result["warnings"][0]["message"].startswith("no loss estimate yet")


def test_csv_asset_details_must_match_on_every_row(client, stored_db):
    body = csv_file("Site,web app,high,yes,,1,2,3,,WordPress,6.4", "Site,web app,critical,yes,,1,2,3,,PHP,8.2")
    result = post(client, body).json()
    assert not result["ok"] and "differ from row 2" in result["errors"][0]["message"]


def test_csv_existing_asset_name_is_an_error(client, stored_db):
    result = post(client, csv_file("logistics customer portal,web app,high,yes,,1,2,3,,X,1")).json()
    assert not result["ok"] and "already in the inventory" in result["errors"][0]["message"]


@pytest.mark.parametrize("body, message", [
    (b"", "file is empty"),
    (b"\xff\xfe\x00b\x00a\x00d", "not UTF-8"),
    (b"name,price\r\nTea,10\r\n", "missing column(s): 'System name', 'Type'"),
    ((HEADER + "\r\n").encode(), "no data rows"),
    (csv_file("A,server,high,no,,1,2,3,,X,1,extra,cells"), "cells but the header has"),
])
def test_csv_empty_or_malformed_files_are_refused(client, stored_db, body, message):
    result = post(client, body).json()
    assert not result["ok"] and message in result["errors"][0]["message"]
    assert asset_count(stored_db) == 11


def test_csv_only_csv_files_and_size_limits(client, stored_db, monkeypatch):
    assert post(client, csv_file("A,server,high,no,,1,2,3,,X,1"), filename="inventory.xlsx").status_code == 415
    monkeypatch.setattr(csv_import, "MAX_BYTES", 100)
    assert post(client, b"x" * 101).status_code == 413
    monkeypatch.setattr(csv_import, "MAX_BYTES", 1_000_000)
    monkeypatch.setattr(csv_import, "MAX_ROWS", 2)
    result = post(client, csv_file(*[f"A{i},server,high,no,,1,2,3,,X,1" for i in range(3)])).json()
    assert "the limit is 2" in result["errors"][0]["message"]


def test_csv_formula_cells_are_stored_as_plain_text(client, stored_db):
    """A cell like =HYPERLINK(...) is kept as text; CRQ never evaluates it (export safety is S7-T6)."""
    assert post(client, csv_file('"=HYPERLINK(""http://x"")",server,high,no,,1,2,3,,X,1')).json()["ok"]
    with Session(stored_db) as db:
        assert db.scalar(select(Asset.name).where(Asset.name.like("=HYPERLINK%"))) == '=HYPERLINK("http://x")'


def test_csv_100_assets_import_quickly(client, stored_db):
    import time
    rows = [f"Server {i},server,high,no,,100000,200000,900000,Canonical,Ubuntu,22.04" for i in range(100)]
    started = time.perf_counter()
    result = post(client, csv_file(*rows)).json()
    assert result["ok"] and result["imported_assets"] == 100
    assert time.perf_counter() - started < 30


# ---------- R1-C: owner-friendly template, old headers still work, plain messages ----------
FRIENDLY_HEADER = ",".join(csv_import.FRIENDLY)


def test_csv_friendly_headers_import(client, stored_db):
    body = (FRIENDLY_HEADER + "\r\nShop PC,desktop,high,no,Asha,1000,2000,3000,Microsoft,Windows,10\r\n").encode()
    result = post(client, body).json()
    assert result["ok"] and result["imported_assets"] == 1 and result["imported_software"] == 1


def test_csv_loose_friendly_headers_and_old_headers(client, stored_db):
    loose = "system name,TYPE,How important,Reachable from internet,Software name,Version"
    result = post(client, (loose + "\r\nTill,desktop,medium,yes,Tally,4\r\n").encode()).json()
    assert result["ok"], result
    old = post(client, csv_file("Old style,server,high,no,,1,2,3,,Ubuntu,22.04")).json()
    assert old["ok"] and old["imported_assets"] == 1


def test_csv_friendly_errors(client, stored_db):
    body = (FRIENDLY_HEADER + "\r\nA,desktop,high,no,,1,2,3,,X,1\r\nB,desktop,high,no,,1,2,3,,X,1\r\n"
            "C,desktop,high,maybe,,1,2,3,,X,1\r\nD,desktop,high,no,,1,5,3,,X,1\r\n").encode()
    result = post(client, body).json()
    texts = [e["text"] for e in result["errors"]]
    assert "Row 4: 'Reachable from internet' must be yes or no, got 'maybe'" in texts
    assert "Row 5: 'Loss if hit – likely ₹' (5) must be between 'Loss if hit – low ₹' and 'Loss if hit – high ₹'" in texts
    assert not any("_" in t for t in texts)   # no technical column names


def test_csv_missing_column_names_the_plain_column(client, stored_db):
    result = post(client, b"System name,Type\r\nA,desktop\r\n").json()
    assert "'How important'" in result["errors"][0]["message"] and "criticality" not in result["errors"][0]["message"]
