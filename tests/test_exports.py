"""S7-T6: CSV and JSON exports re-import cleanly, are safe against CSV injection, and contain only
the user's own organisation."""
import csv
import io
import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

import app.api.exports as exports_api
import app.api.findings as findings_api
import app.api.inventory as inventory_api
import app.services.assessment as assessment
from app.intel.ranges import load_nvd
from app.inventory.csv_import import import_csv
from app.inventory.editing import list_inventory
from app.services.exports import safe_cell
from tests.fake_request import OWNER, VIEWER, as_user

pytestmark = pytest.mark.usefixtures("scenarios_counted")   # real data only: these test the scenarios


FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
EVIL = {"name": '=HYPERLINK("http://evil.example","click me")', "asset_type": "+server", "criticality_tier": "high",
        "internet_facing": True, "owner": "@admin", "loss_low_inr": 1000, "loss_likely_inr": 2000, "loss_high_inr": 3000,
        "software": [{"vendor": "-cmd", "product": "=1+2", "version": "@SUM(1)"}]}


def download(name, who=VIEWER):
    response = exports_api.download(who, name)
    return response.status_code, response.body.decode("utf-8"), response.headers


def parse_csv(text):
    assert text.startswith("﻿")   # Excel reads UTF-8 (₹, Indian names) correctly
    return list(csv.DictReader(io.StringIO(text[1:], newline="")))


@pytest.fixture
def with_findings(stored_db):
    with Session(stored_db) as db:
        load_nvd(db, json.loads((FIXTURES / "nvd_log4shell.json").read_text()))
        db.commit()
        assessment.recalculate_risk(db)
    return stored_db


@pytest.mark.parametrize("value, expected", [("=1+2", "'=1+2"), ("+91 98", "'+91 98"), ("-5", "'-5"), ("@SUM(A1)", "'@SUM(A1)"),
                                             ("\tx", "'\tx"), ("Tally", "Tally"), ("a=b", "a=b"), (-5, -5), (2.5, 2.5),
                                             (None, ""), (True, "yes")])
def test_export_cells_are_never_formulas(value, expected):
    assert safe_cell(value) == expected


def test_export_csv_injection_is_made_harmless_and_reimports_exactly(stored_db):
    assert json.loads(inventory_api.add_asset(OWNER, EVIL).body)["ok"]
    status, text, headers = download("inventory.csv")
    assert status == 200 and 'attachment; filename="crq-inventory.csv"' == headers["content-disposition"]
    rows = [r for r in parse_csv(text) if "HYPERLINK" in r["asset_name"]]
    assert rows[0]["asset_name"].startswith("'=HYPERLINK") and rows[0]["asset_type"] == "'+server"
    assert rows[0]["owner"] == "'@admin" and rows[0]["vendor"] == "'-cmd" and rows[0]["product"] == "'=1+2"
    for row in parse_csv(text):   # no cell of the file starts like a formula
        assert not any(str(cell).startswith(("=", "+", "-", "@")) for cell in row.values())
    with Session(stored_db) as db:   # loading the export into another org gives back the exact original text
        result = import_csv(db, 2, text.encode("utf-8"))
        assert result["ok"], result["errors"]
        back = next(a for a in list_inventory(db, 2) if "HYPERLINK" in a["name"])
    assert back["name"] == EVIL["name"] and back["asset_type"] == "+server" and back["owner"] == "@admin"
    assert [(s["vendor"], s["product"], s["version"]) for s in back["software"]] == [("-cmd", "=1+2", "@SUM(1)")]


def test_export_inventory_reimports_cleanly_into_an_empty_org(stored_db):
    _, text, _ = download("inventory.csv")
    with Session(stored_db) as db:
        original = list_inventory(db, 1)
        result = import_csv(db, 2, text.encode("utf-8"))
        assert result["ok"] and result["imported_assets"] == len(original) and not result["errors"]
        copy = list_inventory(db, 2)
    fields = ("name", "asset_type", "criticality_tier", "internet_facing", "owner", "loss_low_inr", "loss_likely_inr", "loss_high_inr")
    same = lambda assets: sorted((tuple(a[f] for f in fields), sorted((s["vendor"], s["product"], s["version"]) for s in a["software"]))
                                 for a in assets)
    assert same(copy) == same(original)
    _, as_json, _ = download("inventory.json")
    assert len(json.loads(as_json)["rows"]) == len(parse_csv(text))


def test_export_findings_csv_and_json_match_the_api(with_findings):
    api = findings_api.findings(VIEWER, include_not_affected=True)["findings"]
    _, text, _ = download("findings.csv")
    _, raw, headers = download("findings.json")
    assert headers["content-type"] == "application/json"
    data = json.loads(raw)
    assert data["export"] == "findings" and len(data["rows"]) == len(api) == len(parse_csv(text)) > 0
    for exported, row, original in zip(data["rows"], parse_csv(text), api):
        assert exported["cve_id"] == row["cve_id"] == original["cve_id"] and exported["label"] == row["label"] == original["label"]
        assert row["reason"] == original["evidence"]["reason"] and exported["ranges"] == row["ranges"]


def test_export_results_numbers_reimport_exactly(stored_db):
    data = assessment.dashboard_payload(1)
    _, text, _ = download("results.csv")
    rows = {(r["kind"], r["id"]): r for r in parse_csv(text)}
    for asset in data["assets"]:
        assert float(rows[("asset", asset["id"])]["expected_loss_per_year_inr"]) == asset["ale"]
        assert float(rows[("asset", asset["id"])]["bad_year_p95_inr"]) == asset["p95"]
    assert float(rows[("total", "cve")]["expected_loss_per_year_inr"]) == data["aggregate_ale"]
    assert len([k for k in rows if k[0] == "scenario"]) == 6   # R1-B: + payment fraud
    payload = json.loads(download("results.json")[1])
    assert payload["about"]["organisation"] == "Evergreen Infotech Solutions"
    assert sum(r["expected_loss_per_year_inr"] for r in payload["rows"] if r["kind"] == "asset") == pytest.approx(data["aggregate_ale"], abs=0.05)


def test_export_contains_only_your_org(stored_db):
    for name in ("inventory.csv", "findings.json", "results.json"):
        status, text, _ = download(name, as_user(org_id=2))
        assert status == 200 and "Logistics Customer Portal" not in text and "EIS-" not in text
    assert download("passwords.csv")[0] == 404
