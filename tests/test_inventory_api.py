"""S2-T3: add, edit and delete assets through the inventory API (same rules as the CSV import)."""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.api.inventory as inventory_api
from app.db.models import Asset
from tests.fake_request import OWNER

NEW = {"name": "Tally server", "asset_type": "server", "criticality_tier": "critical", "internet_facing": False,
       "owner": "Ramesh", "loss_low_inr": "1,00,000", "loss_likely_inr": "3,00,000", "loss_high_inr": "15,00,000",
       "software": [{"vendor": "Tally Solutions", "product": "TallyPrime", "version": "4.1"},
                    {"vendor": "Microsoft", "product": "Windows Server", "version": ""}]}


def body(response):
    return response.status_code, json.loads(response.body)


def test_inventory_api_add_edit_delete(stored_db):
    status, result = body(inventory_api.add_asset(OWNER, dict(NEW)))
    assert status == 201 and result["ok"]
    asset = result["asset"]
    assert asset["source"] == "manual" and asset["loss_likely_inr"] == 300_000
    assert [s["product"] for s in asset["software"]] == ["TallyPrime", "Windows Server"]
    assert result["warnings"] == ['version of Windows Server is missing (saved; add it later so CRQ can check it for known problems)']
    assert len(inventory_api.inventory_list(OWNER)["assets"]) == 12

    edited = {**NEW, "name": "Tally server (main)", "software": [{"vendor": "Tally Solutions", "product": "TallyPrime", "version": "5.0"}]}
    status, result = body(inventory_api.edit_asset(OWNER, asset["id"], edited))
    assert status == 200 and result["asset"]["name"] == "Tally server (main)"
    assert [(s["product"], s["version"]) for s in result["asset"]["software"]] == [("TallyPrime", "5.0")]

    gone = inventory_api.remove_asset(OWNER, asset["id"])
    assert gone["ok"] and gone["name"] == "Tally server (main)" and gone["programs"] == 1 and gone["left"] == 11 and gone["undo"]
    assert len(inventory_api.inventory_list(OWNER)["assets"]) == 11
    assert body(inventory_api.remove_asset(OWNER, asset["id"]))[0] == 404


def test_inventory_api_uses_the_same_rules_as_csv(stored_db):
    bad = {**NEW, "loss_low_inr": "5,00,000", "loss_high_inr": "2,00,000",
           "software": [{"product": "X", "version": "1"}, {"product": "x", "version": "1"}, {"vendor": "Only vendor"}]}
    status, result = body(inventory_api.add_asset(OWNER, bad))
    assert status == 422 and not result["ok"]
    assert "loss_low (5,00,000) is bigger than loss_high (2,00,000)" in result["errors"]
    assert "software 2: X is listed twice" in result["errors"][-2:] or any("listed twice" in e for e in result["errors"])
    assert any(e.startswith("software 3: product is missing") for e in result["errors"])
    with Session(stored_db) as db:
        assert db.scalar(select(Asset).where(Asset.name == "Tally server")) is None


def test_inventory_api_name_must_be_unique_but_editing_keeps_own_name(stored_db):
    status, result = body(inventory_api.add_asset(OWNER, {**NEW, "name": "LOGISTICS customer portal"}))
    assert status == 422 and "already exists" in result["errors"][0]
    with Session(stored_db) as db:
        web = db.get(Asset, "EIS-WEB-01")
        same = {"name": web.name, "asset_type": web.asset_type, "criticality_tier": web.criticality_tier,
                "internet_facing": web.internet_facing, "loss_low_inr": web.loss_low_inr,
                "loss_likely_inr": web.loss_likely_inr, "loss_high_inr": web.loss_high_inr,
                "software": [{"vendor": s.vendor, "product": s.product, "version": s.version} for s in web.software]}
    status, result = body(inventory_api.edit_asset(OWNER, "EIS-WEB-01", same))
    assert status == 200 and result["asset"]["source"] == "imported"   # editing keeps the source label
    # The software rows (and their known CVEs) are reused, so the risk is unchanged.
    assert result["asset"]["software"][0]["cve_ids"] == ["CVE-2021-44228"]


def test_inventory_api_edit_unknown_asset_is_404(stored_db):
    assert body(inventory_api.edit_asset(OWNER, "NOPE", dict(NEW)))[0] == 404


def test_inventory_api_rejects_non_object_and_huge_software_lists(stored_db):
    assert body(inventory_api.add_asset(OWNER, [1, 2]))[0] == 422
    status, result = body(inventory_api.add_asset(OWNER, {**NEW, "software": [{"product": f"P{i}"} for i in range(201)]}))
    assert status == 422 and "at most 200" in result["errors"][-1]
