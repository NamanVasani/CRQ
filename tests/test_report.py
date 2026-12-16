"""S7-T4: the print-ready report. Summary, top risks, fix plan, NOT ASSESSED, assumptions and data
dates, for one organisation only; every value escaped; A4 print styles; no internet."""
import json
import re
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

import app.api.inventory as inventory_api
import app.api.planner as planner_api
import app.api.report as report_api
import app.services.assessment as assessment
from app.config import WEB_DIR
from app.intel.ranges import load_nvd
from app.main import app
from tests.asgi_client import Client
from tests.fake_request import OWNER, VIEWER

pytestmark = pytest.mark.usefixtures("scenarios_counted")   # real data only: these test the scenarios


FIXTURES = Path(__file__).parent / "fixtures" / "feeds"


@pytest.fixture
def with_unknown(stored_db):
    """Log4Shell ranges loaded, and log4j with an unknown version on the database server."""
    with Session(stored_db) as db:
        load_nvd(db, json.loads((FIXTURES / "nvd_log4shell.json").read_text()))
        db.commit()
        assessment.recalculate_risk(db)
    inventory_api.software_add(OWNER, [{"asset_id": "EIS-DB-01", "vendor": "", "product": "log4j-core", "version_unknown": True}])
    return stored_db


def html(response):
    return response.body.decode()


def test_report_has_every_section_and_its_numbers_add_up(with_unknown):
    data = report_api.report_json(VIEWER)
    summary = data["summary"]
    assert summary["total_ale"] == pytest.approx(summary["cve_ale"] + summary["other_ale"], abs=0.01)
    dashboard = assessment.dashboard_payload(1)
    assert summary["cve_ale"] == dashboard["aggregate_ale"]   # the same numbers as the screen
    assert data["top_assets"][0]["ale"] == max(a["ale"] for a in dashboard["assets"])
    assert len(data["top_assets"]) <= 5 and len(data["top_scenarios"]) == 6
    assert data["org"] == "Evergreen Infotech Solutions" and data["prepared_by"] == "viewer@example.in"
    assert set(data["data_dates"]["feeds"]) == {"epss", "kev", "nvd"}
    assert any("λ rule" in a for a in data["assumptions"]) and any("labelled default" in a for a in data["assumptions"])


def test_report_lists_what_was_not_assessed(with_unknown):
    na = report_api.report_json(VIEWER)["not_assessed"]
    assert any(f["cve_id"] == "CVE-2021-44228" and f["asset"] == "Shipment Production Database" for f in na["unknown_findings"])
    assert na["software_not_checked"] and na["not_modelled"]
    assert na["controls_answered_no"]   # nothing answered yet: every protection is listed as not counted
    page = html(report_api.report_page(VIEWER))
    assert "4. Not assessed (what this report does NOT cover)" in page
    assert "Nothing below is counted as safe" in page and "CVE-2021-44228 · log4j-core on Shipment Production Database" in page


def test_report_includes_the_fix_plan_with_a_budget(with_unknown):
    assert "No budget plan in this report" in html(report_api.report_page(OWNER))
    planner_api.save_options(OWNER, [{"name": "Patch Log4j", "cost_inr": 40000,
                                       "fixes": [{"asset_id": "EIS-WEB-01", "cve_id": "CVE-2021-44228"}]}])
    assert "no budget was given" in html(report_api.report_page(OWNER))
    page = html(report_api.report_page(OWNER, "1,00,000"))
    assert "Spend ₹40,000 → reduce expected loss by ₹" in page and "Patch Log4j" in page
    assert "same random numbers" in page
    assert report_api.report_page(OWNER, "lots").status_code == 422


def test_report_escapes_everything_and_uses_only_local_files(stored_db):
    inventory_api.add_asset(OWNER, {"name": "<script>alert(1)</script>", "asset_type": "x", "criticality_tier": "critical",
                                    "internet_facing": True, "loss_low_inr": 1, "loss_likely_inr": 2, "loss_high_inr": 900000000,
                                    "software": [{"vendor": "Apache", "product": "Log4j", "version": "2.14.1"}]})
    page = html(report_api.report_page(OWNER))
    assert "<script>alert" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert not re.search(r"https?://", page)
    assert sorted(re.findall(r'(?:src|href)="(/static/[^"]+)"', page)) == ["/static/css/report.css", "/static/js/report.js"]
    css = (WEB_DIR / "static" / "css" / "report.css").read_text()
    assert "@page { size: A4;" in css and "@media print" in css


def test_report_needs_login_and_shows_only_your_org(stored_db, monkeypatch):
    a, b = Client(app), Client(app)
    assert a.get("/report").status == 303
    assert a.signup("a@example.in", "correct horse battery").status == 201
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    assert b.signup("b@example.in", "correct horse battery").status == 201
    assert "Logistics Customer Portal" in a.get("/report").body.decode()
    page_b = b.get("/report").body.decode()
    assert "Logistics Customer Portal" not in page_b and "b@example.in" in page_b
    assert b.get("/api/report").json()["summary"]["assets"] == 0
