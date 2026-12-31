"""S2-T6: software table (one row per program on one asset) and the local catalogue."""
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.api.inventory as inventory_api
from app.db.models import Software, asset_software
from app.inventory.catalogue import CATALOGUE_FILE, find, products
from tests.fake_request import OWNER


def body(response):
    return response.status_code, json.loads(response.body)


def rows_of(asset_id):
    return inventory_api.software_list(OWNER, asset_id=asset_id)["rows"]


# ---------- catalogue ----------
def test_catalogue_file_is_well_formed():
    data = json.loads(CATALOGUE_FILE.read_text())
    items = data["products"]
    assert 80 <= len(items) <= 150
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids))
    pairs = [(item["vendor"].lower(), item["product"].lower()) for item in items]
    assert len(pairs) == len(set(pairs))
    for item in items:
        assert set(item) == {"id", "category", "vendor", "product", "versions", "aliases", "cpe"}
        assert item["vendor"] and item["product"]
        assert len(item["versions"]) == len(set(item["versions"])) <= 10
        # cpe: an NVD CPE 2.3 "part:vendor:product" prefix, or null when not certain.
        assert item["cpe"] is None or re.fullmatch(r"cpe:2\.3:[aoh]:[^:\s]+:[^:\s]+", item["cpe"]), item
    names = {item["product"] for item in items}
    for must in ("TallyPrime", "WordPress", "AnyDesk", "TeamViewer", "MySQL", "PHP", "Chrome", "Firefox", "Office"):
        assert must in names


def test_catalogue_search_suggests_products_and_versions(stored_db):
    found = inventory_api.catalogue_search(OWNER, "tal")["products"]
    assert [p["product"] for p in found[:2]] == ["TallyPrime", "Tally.ERP 9"]
    assert found[0]["vendor"] == "Tally Solutions" and "4.1" in found[0]["versions"]
    assert inventory_api.catalogue_search(OWNER, "")["products"] == []
    assert len(inventory_api.catalogue_search(OWNER, "a")["products"]) == 10          # capped
    # The customer's own software appears too, marked as not in the catalogue.
    own = inventory_api.catalogue_search(OWNER, "moveit")["products"]
    assert own == [{"id": None, "vendor": "", "product": "Progress MOVEit Transfer", "versions": ["2023.0.0"], "in_catalogue": False}]
    assert inventory_api.catalogue_versions(OWNER, "tally-solutions-tallyprime")["versions"][:2] == ["7.2", "7.1"]   # newer real releases (Tally release notes)
    assert body(inventory_api.catalogue_versions(OWNER, "nope"))[0] == 404


def test_catalogue_find_uses_aliases_and_optional_vendor():
    assert find("", "NGINX")["product"] == "nginx"
    assert find("Tally Solutions", "tally")["product"] == "TallyPrime"
    assert find("Someone Else", "TallyPrime") is None
    assert find("", "My shop app") is None
    assert all(item["versions"] != ["6.6"] or item["product"] != "Tally.ERP 9" for item in products())


# ---------- software rows ----------
def test_software_table_lists_one_row_per_link(stored_db):
    rows = inventory_api.software_list(OWNER)["rows"]
    assert len(rows) == 12
    web = [r for r in rows if r["asset_id"] == "EIS-WEB-01"]
    assert {r["product"] for r in web} == {"Apache Log4j", "NGINX"}
    assert all(r["source"] == "imported" and r["version_status"] == "known" for r in web)
    assert {r["product"]: r["in_catalogue"] for r in web} == {"Apache Log4j": True, "NGINX": True}
    assert len(inventory_api.software_list(OWNER, q="nginx")["rows"]) == 1


def test_software_table_add_many_rows_all_or_nothing(stored_db):
    new = [{"asset_id": "EIS-WEB-01", "vendor": "Tally Solutions", "product": "TallyPrime", "version": "4.1"},
           {"asset_id": "EIS-WEB-01", "vendor": "Microsoft", "product": "Windows", "version": "", "version_unknown": True},
           {"asset_id": "EIS-WEB-01", "vendor": "Ravi Infotech", "product": "Billing Pro", "version": "2.3"}]
    status, result = body(inventory_api.software_add(OWNER, new + [{"asset_id": "EIS-WEB-01", "product": "Busy", "version": ""}]))
    assert status == 422 and result["added"] == 0
    assert result["errors"] == ['row 4: Busy: pick a version, type one, or choose "I don\'t know my version"']
    assert len(rows_of("EIS-WEB-01")) == 2                          # nothing saved

    status, result = body(inventory_api.software_add(OWNER, new))
    assert status == 201 and result["added"] == 3
    assert result["warnings"] == ['row 2: version of Windows is unknown (you chose "I don\'t know"; add it later so CRQ can check it for known security holes)']
    rows = {r["product"]: r for r in rows_of("EIS-WEB-01")}
    assert rows["TallyPrime"]["version"] == "4.1" and rows["TallyPrime"]["in_catalogue"]
    assert rows["Windows"]["version"] is None and rows["Windows"]["version_status"] == "owner_unknown"
    assert rows["Billing Pro"]["in_catalogue"] is False and rows["Billing Pro"]["source"] == "manual"


def test_software_table_uses_the_shared_rules(stored_db):
    bad = [{"asset_id": "NOPE", "product": "X", "version": "1"},
           {"asset_id": "EIS-WEB-01", "vendor": "Only vendor"},
           {"asset_id": "EIS-WEB-01", "product": "X" * 201, "version": "1"},
           {"asset_id": "EIS-WEB-01", "product": "NGINX", "version": "1.24.0"},            # already on the asset
           {"asset_id": "EIS-WEB-01", "product": "Y", "version": "1", "version_unknown": True},
           {"asset_id": "EIS-WEB-01", "product": "Z", "version": "1"},
           {"asset_id": "EIS-WEB-01", "product": "z", "version": "1"}]                       # listed twice
    status, result = body(inventory_api.software_add(OWNER, bad))
    assert status == 422
    errors = result["errors"]
    assert "row 1: asset not found" in errors
    assert any(e.startswith("row 2: product is missing") for e in errors)
    assert any(e.startswith("row 3: product is longer than 200") for e in errors)
    assert "row 4: NGINX 1.24.0 is already on this asset" in errors
    assert any(e.startswith("row 5: Y: give a version or choose") for e in errors)
    assert "row 7: z 1 is already on this asset" in errors
    assert body(inventory_api.software_add(OWNER, []))[0] == 422
    assert body(inventory_api.software_add(OWNER, [{"product": "P"}] * 201))[0] == 422


def test_software_table_edit_moves_the_link_and_keeps_shared_rows(stored_db):
    inventory_api.software_add(OWNER, [{"asset_id": "EIS-WEB-01", "product": "PostgreSQL", "version": "15.6"}])
    with Session(stored_db) as db:
        shared = db.scalar(select(Software).where(Software.product == "PostgreSQL"))
        shared_id, owners = shared.id, len(db.execute(select(asset_software).where(asset_software.c.software_id == shared.id)).all())
    assert owners == 2                                              # the seed DB asset + EIS-WEB-01
    status, result = body(inventory_api.software_edit(OWNER, "EIS-WEB-01", shared_id,
                                                      {"vendor": "PostgreSQL", "product": "PostgreSQL", "version": "16"}))
    assert status == 200 and result["row"]["version"] == "16" and result["row"]["source"] == "manual"
    with Session(stored_db) as db:
        assert db.get(Software, shared_id).version == "15.6"          # shared row untouched
    other = [r for r in inventory_api.software_list(OWNER, q="postgresql")["rows"] if r["asset_id"] != "EIS-WEB-01"]
    assert [r["version"] for r in other] == ["15.6"]

    # Editing an imported row keeps its source; "I don't know" is stored as no version.
    nginx = next(r for r in rows_of("EIS-WEB-01") if r["product"] == "NGINX")
    status, result = body(inventory_api.software_edit(OWNER, "EIS-WEB-01", nginx["software_id"],
                                                      {"vendor": "", "product": "NGINX", "version_unknown": True}))
    assert status == 200 and result["row"]["source"] == "imported"
    assert result["row"]["version"] is None and result["row"]["version_status"] == "owner_unknown"

    log4j = next(r for r in rows_of("EIS-WEB-01") if r["product"] == "Apache Log4j")
    status, result = body(inventory_api.software_edit(OWNER, "EIS-WEB-01", log4j["software_id"], {"product": "PostgreSQL", "version": "16", "vendor": "PostgreSQL"}))
    assert status == 422 and "already on this asset" in result["errors"][0]
    assert body(inventory_api.software_edit(OWNER, "EIS-WEB-01", 99999, {"product": "A", "version": "1"}))[0] == 404
    assert body(inventory_api.software_edit(OWNER, "EIS-WEB-01", log4j["software_id"], {"product": "A", "version": ""}))[0] == 422


def test_software_table_delete_removes_from_one_asset_only(stored_db):
    inventory_api.software_add(OWNER, [{"asset_id": "EIS-WEB-01", "product": "PostgreSQL", "version": "15.6"}])
    row = next(r for r in rows_of("EIS-WEB-01") if r["product"] == "PostgreSQL")
    assert inventory_api.software_delete(OWNER, "EIS-WEB-01", row["software_id"]) == {"ok": True}
    assert "PostgreSQL" not in {r["product"] for r in rows_of("EIS-WEB-01")}
    assert len(inventory_api.software_list(OWNER, q="postgresql")["rows"]) == 1   # still on its other asset
    assert body(inventory_api.software_delete(OWNER, "EIS-WEB-01", row["software_id"]))[0] == 404


# ---------- never assume a version (B4) and the quality panel (B5) ----------
def test_software_table_questionnaire_never_assumes_a_version(stored_db):
    result = inventory_api.questionnaire_answers(OWNER, {"tally": "erp9", "windows": "unknown", "remote": "anydesk"})
    assert json.loads(result.body)["ok"]
    rows = {r["product"]: r for r in inventory_api.software_list(OWNER)["rows"] if r["source"] == "self-reported"}
    assert rows["Tally.ERP 9"]["version"] is None and rows["Tally.ERP 9"]["version_status"] == "missing"
    assert rows["Windows"]["version_status"] == "owner_unknown"     # the owner said "I don't know"
    assert rows["AnyDesk"]["version_status"] == "missing"           # never asked, so missing


def test_software_table_quality_counts_unknown_missing_and_unlisted(stored_db):
    before = inventory_api.quality(OWNER)
    assert (before["software_version_unknown"], before["software_version_missing"]) == (0, 0)
    unlisted = before["software_not_in_catalogue"]
    inventory_api.software_add(OWNER, [
        {"asset_id": "EIS-WEB-01", "product": "Windows", "vendor": "Microsoft", "version_unknown": True},
        {"asset_id": "EIS-WEB-01", "product": "Billing Pro", "version": "2"}])
    inventory_api.questionnaire_answers(OWNER, {"remote": "anydesk"})
    q = inventory_api.quality(OWNER)
    assert q["software_version_unknown"] == 1 and q["software_version_missing"] == 1
    assert q["software_without_version"] == 2
    assert q["software_not_in_catalogue"] == unlisted + 1
    assert "Billing Pro on Logistics Customer Portal" in q["not_in_catalogue"]
