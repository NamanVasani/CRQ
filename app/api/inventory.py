"""Inventory API (S2): list, add, edit and delete assets (S2-T3); CSV template and import (S2-T2);
guided questionnaire (S2-T4); data-quality panel (S2-T5).

POST /api/inventory/import takes the CSV file as the raw request body (the browser sends the
file directly), with ?filename=… so only .csv files are accepted. The body is read in pieces and
refused as soon as it passes the size limit.
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.db.session import engine
from app.inventory import csv_import, editing, questionnaire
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
