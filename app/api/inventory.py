"""Inventory API (S2): list, add, edit and delete assets (S2-T3); CSV template and import (S2-T2);
guided questionnaire (S2-T4); data-quality panel (S2-T5); software table and catalogue (S2-T6).

POST /api/inventory/import takes the CSV file as the raw request body (the browser sends the
file directly), with ?filename=… so only .csv files are accepted. The body is read in pieces and
refused as soon as it passes the size limit.
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.db.session import engine
from app.inventory import catalogue, csv_import, editing, questionnaire, software_rows
from app.inventory.quality import inventory_quality
from app.services.assessment import recalculate_risk

router = APIRouter(prefix="/api/inventory")


@router.get("/template.csv")
def csv_template():
    return Response(csv_import.template_csv(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="crq-inventory-template.csv"'})


def refused(message, status):
    return JSONResponse({"ok": False, "imported_assets": 0, "imported_software": 0,
                         "errors": [{"row": None, "message": message}], "warnings": []}, status_code=status)


@router.post("/import")
async def import_inventory(request: Request, filename: str = ""):
    if not filename.lower().endswith(".csv"):
        return refused("only .csv files can be imported", 415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > csv_import.MAX_BYTES:
            return refused(f"file is bigger than {csv_import.MAX_BYTES // 1_000_000} MB", 413)
    with Session(engine) as db:
        result = csv_import.import_csv(db, bytes(raw))
        if result["ok"]:
            recalculate_risk(db)
    return JSONResponse(result, status_code=200 if result["ok"] else 422)


@router.get("")
def inventory_list():
    with Session(engine) as db:
        return {"assets": editing.list_inventory(db)}


def saved(db, data, asset_id=None):
    if not isinstance(data, dict):
        return JSONResponse({"ok": False, "errors": ["send one asset as a JSON object"], "warnings": []}, status_code=422)
    asset, errors, warnings = editing.save_asset(db, data, asset_id)
    if errors:
        status = 404 if errors == ["asset not found"] else 422
        return JSONResponse({"ok": False, "errors": errors, "warnings": warnings}, status_code=status)
    recalculate_risk(db)
    return JSONResponse({"ok": True, "asset": asset, "warnings": warnings}, status_code=200 if asset_id else 201)


@router.post("/assets")
def add_asset(data: dict = Body(...)):
    with Session(engine) as db:
        return saved(db, data)


@router.put("/assets/{asset_id}")
def edit_asset(asset_id: str, data: dict = Body(...)):
    with Session(engine) as db:
        return saved(db, data, asset_id)


@router.delete("/assets/{asset_id}")
def remove_asset(asset_id: str):
    with Session(engine) as db:
        if not editing.delete_asset(db, asset_id):
            return JSONResponse({"ok": False, "errors": ["asset not found"]}, status_code=404)
        recalculate_risk(db)
    return {"ok": True}


@router.get("/questionnaire")
def questionnaire_questions():
    return {"questions": questionnaire.public_questions()}


@router.post("/questionnaire")
def questionnaire_answers(answers: dict = Body(...)):
    with Session(engine) as db:
        result = questionnaire.answer_question(db, answers)
        if result["created"]:
            recalculate_risk(db)
    return JSONResponse(result, status_code=200 if result["ok"] else 422)


@router.get("/quality")
def quality():
    with Session(engine) as db:
        return inventory_quality(db)


# ---------- software table (S2-T6) ----------
@router.get("/software")
def software_list(q: str = "", asset_id: str = ""):
    with Session(engine) as db:
        return {"rows": software_rows.list_rows(db, q, asset_id or None)}


@router.post("/software")
def software_add(rows: list = Body(...)):
    with Session(engine) as db:
        ok, errors, warnings, added = software_rows.add_rows(db, rows)
        if ok:
            recalculate_risk(db)
    return JSONResponse({"ok": ok, "added": added, "errors": errors, "warnings": warnings}, status_code=201 if ok else 422)


@router.put("/software/{asset_id}/{software_id}")
def software_edit(asset_id: str, software_id: int, data: dict = Body(...)):
    with Session(engine) as db:
        row, errors, warnings = software_rows.edit_row(db, asset_id, software_id, data)
        if errors:
            status = 404 if errors == ["software row not found"] else 422
            return JSONResponse({"ok": False, "errors": errors, "warnings": warnings}, status_code=status)
        recalculate_risk(db)
    return JSONResponse({"ok": True, "row": row, "warnings": warnings})


@router.delete("/software/{asset_id}/{software_id}")
def software_delete(asset_id: str, software_id: int):
    with Session(engine) as db:
        if not software_rows.delete_row(db, asset_id, software_id):
            return JSONResponse({"ok": False, "errors": ["software row not found"]}, status_code=404)
        recalculate_risk(db)
    return {"ok": True}


@router.get("/catalogue")
def catalogue_search(q: str = ""):
    with Session(engine) as db:
        return {"products": catalogue.search(db, q[:100])}


@router.get("/catalogue/{entry_id}/versions")
def catalogue_versions(entry_id: str):
    with Session(engine) as db:
        found = catalogue.versions(db, entry_id)
    if found is None:
        return JSONResponse({"ok": False, "errors": ["product not in the catalogue"]}, status_code=404)
    return {"versions": found}
