"""Inventory API (S2): list, add, edit and delete assets (S2-T3); CSV template and import (S2-T2);
guided questionnaire (S2-T4); data-quality panel (S2-T5); software table and catalogue (S2-T6).

S7-T2: every route reads and changes only the logged-in user's organisation; changes need the
analyst or owner role (viewers read only).

POST /api/inventory/import takes the CSV file as the raw request body (the browser sends the
file directly), with ?filename=… so only .csv files are accepted. The body is read in pieces and
refused as soon as it passes the size limit.
"""
from fastapi import APIRouter, Body, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.scope import need
from app.db.models import Asset
from app.db.session import engine
from app.intel.software_status import asset_status
from app.inventory import catalogue, csv_import, editing, excel, questionnaire, removal, software_rows, upload
from app.inventory.quality import inventory_quality
from app.services import audit
from app.services.assessment import recalculate_risk

router = APIRouter(prefix="/api/inventory")


@router.get("/template.xlsx")
def excel_template():
    return Response(excel.template_xlsx(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="crq-inventory-template.xlsx"'})


@router.get("/template.csv")
def csv_template():
    return Response(csv_import.template_csv(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="crq-inventory-template.csv"'})


def refused(message, status):
    return JSONResponse({"ok": False, "imported_assets": 0, "imported_software": 0,
                         "errors": [{"row": None, "message": message}], "warnings": []}, status_code=status)


@router.post("/import")
async def import_inventory(request: Request, filename: str = ""):
    scope = need(request, "analyst")
    if not filename.lower().endswith(".csv"):
        return refused("only .csv files can be imported", 415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > csv_import.MAX_BYTES:
            return refused(f"file is bigger than {csv_import.MAX_BYTES // 1_000_000} MB", 413)
    def work():   # CSV-1: in a worker thread, so a long import never freezes the whole site
        with Session(engine) as db:
            done = csv_import.import_csv(db, scope.org_id, bytes(raw))
            if done["ok"]:
                recalculate_risk(db, org_id=scope.org_id)
        return done
    result = await run_in_threadpool(work)
    if result["ok"]:
        audit.record(scope, "inventory.import", filename[:200], {"assets": result["imported_assets"],
                                                                 "software_rows": result["imported_software"],
                                                                 "warnings": len(result["warnings"])})
    return JSONResponse(result, status_code=200 if result["ok"] else 422)


# ---------- CSV-1: upload as a background job, with live steps and a preview ----------
def no_job():
    return JSONResponse({"ok": False, "error": "This upload is no longer known (CRQ restarted or it is over an hour old). "
                                               "Please upload the file again."}, status_code=404)


def still_busy():
    return JSONResponse({"ok": False, "error": "CRQ is still working on your other upload. Wait until it is finished (or cancel it), then try again."},
                        status_code=429)


@router.post("/uploads")
async def upload_start(request: Request, filename: str = ""):
    """Read the file into memory and start the job; answers at once with the job (state "running")."""
    scope = need(request, "analyst")
    if filename.lower().endswith(".pdf"):   # L10: Excel advice does not help someone with a PDF
        return JSONResponse({"ok": False, "error": excel.PDF}, status_code=415)
    if not filename.lower().endswith((".csv", ".xlsx", ".xls", ".xlsm", ".xlsb")):   # the content decides the rest (a renamed file)
        return JSONResponse({"ok": False, "error": "CRQ reads Excel (.xlsx) and CSV files. Save your list as one of these, then upload it."}, status_code=415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > csv_import.MAX_BYTES:
            return JSONResponse({"ok": False, "error": f"The file is bigger than {csv_import.MAX_BYTES // 1_000_000} MB."},
                                status_code=413)
    try:
        job = upload.start_read(engine, scope.org_id, scope.user_id, filename, bytes(raw))
    except upload.Busy:
        return still_busy()
    return JSONResponse({"ok": True, **upload.public(job)}, status_code=202)


@router.get("/uploads/{job_id}")
def upload_status(request: Request, job_id: str):
    scope = need(request)
    job = upload.get(job_id, scope.org_id)
    return {"ok": True, **upload.public(job)} if job else no_job()


@router.post("/uploads/{job_id}/save")
def upload_save(request: Request, job_id: str, data: dict = Body(default={})):
    """{"edits": {system key: {"skip", "name", "criticality", "internet_facing"}}, "version_for": "server" | "app",
    "update_existing": true to update systems whose name is already in the list (deep test)}."""
    scope = need(request, "analyst")
    job = upload.get(job_id, scope.org_id)
    if not job:
        return no_job()
    edits = data.get("edits") if isinstance(data.get("edits"), dict) else {}
    try:
        started = upload.start_save(engine, job, scope, edits, data.get("version_for"), data.get("update_existing") is True)
    except upload.Busy:
        return still_busy()
    if not started:
        return JSONResponse({"ok": False, "error": "This upload is not waiting to be saved.", **upload.public(job)}, status_code=409)
    return JSONResponse({"ok": True, **upload.public(job)}, status_code=202)


@router.post("/uploads/{job_id}/cancel")
def upload_cancel(request: Request, job_id: str):
    scope = need(request, "analyst")
    job = upload.get(job_id, scope.org_id)
    if not job:
        return no_job()
    if not upload.cancel(job):
        return JSONResponse({"ok": False, "error": "Too late to cancel: your systems are already saved.", **upload.public(job)},
                            status_code=409)
    return {"ok": True, **upload.public(job)}


@router.get("")
def inventory_list(request: Request):
    scope = need(request)
    with Session(engine) as db:
        assets = editing.list_inventory(db, scope.org_id)
        return {"assets": assets, "default_tab": editing.default_tab(db, scope.org_id, assets)}


def saved(db, scope, data, asset_id=None):
    if not isinstance(data, dict):
        return JSONResponse({"ok": False, "errors": ["send one asset as a JSON object"], "warnings": []}, status_code=422)
    old = editing.org_asset(db, scope.org_id, asset_id) if asset_id else None
    before = editing.asset_details(old) if old else None
    asset, errors, warnings = editing.save_asset(db, scope.org_id, data, asset_id)
    if errors:
        status = 404 if errors == ["asset not found"] else 422
        return JSONResponse({"ok": False, "errors": errors, "warnings": warnings}, status_code=status)
    recalculate_risk(db, org_id=scope.org_id)
    if asset_id:
        audit.record(scope, "asset.edit", f"{asset['name']} ({asset['id']})", {"changed": audit.changes(before, asset)})
    else:
        audit.record(scope, "asset.add", f"{asset['name']} ({asset['id']})", {"asset": asset})
    return JSONResponse({"ok": True, "asset": asset, "warnings": warnings}, status_code=200 if asset_id else 201)


@router.post("/assets")
def add_asset(request: Request, data: dict = Body(...)):
    scope = need(request, "analyst")
    with Session(engine) as db:
        return saved(db, scope, data)


@router.put("/assets/{asset_id}")
def edit_asset(request: Request, asset_id: str, data: dict = Body(...)):
    scope = need(request, "analyst")
    with Session(engine) as db:
        return saved(db, scope, data, asset_id)


@router.delete("/assets/{asset_id}")
def remove_asset(request: Request, asset_id: str):
    """My Business "I don't use this". {"name", "programs", "undo": token for POST /assets/undo, "left": systems left}."""
    scope = need(request, "analyst")
    with Session(engine) as db:
        old = editing.org_asset(db, scope.org_id, asset_id)
        before = editing.asset_details(old) if old else None
        gone = removal.remove(db, scope.org_id, asset_id)
        if gone is None:
            return JSONResponse({"ok": False, "errors": [removal.NOT_FOUND], "code": "not_found"}, status_code=404)
        audit.record(scope, "asset.delete", f"{gone['name']} ({asset_id})", {"asset": before})   # it is gone: logged even if the next step fails
        recalculate_risk(db, org_id=scope.org_id)
    return {"ok": True, **gone}


@router.post("/assets/undo")
def undo_remove(request: Request, data: dict = Body(...)):
    """{"undo": token}: put the system that was just removed back as it was (also its ticks and alerts)."""
    scope = need(request, "analyst")
    with Session(engine) as db:
        status, answer = removal.undo(db, scope.org_id, data.get("undo"))
        if status == 200 and not answer["again"]:
            audit.record(scope, "asset.restore", f"{answer['name']} ({answer['asset_id']})")
            recalculate_risk(db, org_id=scope.org_id)
    return JSONResponse(answer, status_code=status)


@router.get("/questionnaire")
def questionnaire_questions():
    return {"questions": questionnaire.public_questions()}


@router.post("/questionnaire")
def questionnaire_answers(request: Request, answers: dict = Body(...)):
    scope = need(request, "analyst")
    with Session(engine) as db:
        result = questionnaire.answer_question(db, scope.org_id, answers)
        if result["created"]:
            recalculate_risk(db, org_id=scope.org_id)
    if result["created"]:
        audit.record(scope, "inventory.questionnaire", ", ".join(result["created"]), {"answers": answers})
    return JSONResponse(result, status_code=200 if result["ok"] else 422)


@router.get("/quality")
def quality(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return inventory_quality(db, scope.org_id)


# ---------- software table (S2-T6) ----------
@router.get("/software")
def software_list(request: Request, q: str = "", asset_id: str = ""):
    scope = need(request)
    with Session(engine) as db:
        return {"rows": software_rows.list_rows(db, scope.org_id, q, asset_id or None)}


@router.post("/software")
def software_add(request: Request, rows: list = Body(...)):
    scope = need(request, "analyst")
    with Session(engine) as db:
        ok, errors, warnings, added = software_rows.add_rows(db, scope.org_id, rows)
        if ok:
            recalculate_risk(db, org_id=scope.org_id)
    if ok:
        audit.record(scope, "software.add", f"{added} row(s)", {"rows": rows})
    return JSONResponse({"ok": ok, "added": added, "errors": errors, "warnings": warnings}, status_code=201 if ok else 422)


@router.put("/software/{asset_id}/{software_id}")
def software_edit(request: Request, asset_id: str, software_id: int, data: dict = Body(...)):
    scope = need(request, "analyst")
    with Session(engine) as db:
        before = next((r for r in software_rows.list_rows(db, scope.org_id, asset_id=asset_id) if r["software_id"] == software_id), None)
        row, errors, warnings = software_rows.edit_row(db, scope.org_id, asset_id, software_id, data)
        if errors:
            status = 404 if errors == ["software row not found"] else 422
            return JSONResponse({"ok": False, "errors": errors, "warnings": warnings}, status_code=status)
        recalculate_risk(db, org_id=scope.org_id)
    audit.record(scope, "software.edit", f"{row['product']} on {row['asset_name']}", {"changed": audit.changes(before, row)})
    return JSONResponse({"ok": True, "row": row, "warnings": warnings})


@router.delete("/software/{asset_id}/{software_id}")
def software_delete(request: Request, asset_id: str, software_id: int):
    scope = need(request, "analyst")
    with Session(engine) as db:
        before = next((r for r in software_rows.list_rows(db, scope.org_id, asset_id=asset_id) if r["software_id"] == software_id), None)
        if not software_rows.delete_row(db, scope.org_id, asset_id, software_id):
            return JSONResponse({"ok": False, "errors": ["software row not found"]}, status_code=404)
        recalculate_risk(db, org_id=scope.org_id)
    audit.record(scope, "software.delete", f"{before['product']} on {before['asset_name']}", {"row": before})
    return {"ok": True}


@router.get("/catalogue")
def catalogue_search(request: Request, q: str = ""):
    scope = need(request)
    with Session(engine) as db:
        return {"products": catalogue.search(db, scope.org_id, q[:100])}


@router.get("/catalogue/{entry_id}/versions")
def catalogue_versions(request: Request, entry_id: str, newer_than: str | None = None):
    """Newest first; newer_than = the version the system has now (Mark done), so every newer fix version is listed."""
    scope = need(request)
    with Session(engine) as db:
        found = catalogue.versions(db, scope.org_id, entry_id, (newer_than or "")[:64] or None)
    if found is None:
        return JSONResponse({"ok": False, "errors": ["product not in the catalogue"]}, status_code=404)
    return {"versions": found}


# ---------- truthful statuses and end of life (R1-A) ----------
@router.get("/status")
def inventory_status(request: Request):
    """Per asset and per software row: the status code, its words, one plain step, KEV count and end of life."""
    scope = need(request)
    with Session(engine) as db:
        assets = db.scalars(select(Asset).where(Asset.org_id == scope.org_id).order_by(Asset.name))
        return {"assets": [{"asset_id": a.id, "asset_name": a.name, **asset_status(db, a)} for a in assets]}


@router.get("/end-of-life")
def end_of_life(request: Request):
    """R1-A, for the Action Plan: every software row that is out of support or ends within 180 days.

    Each item: asset_id, asset_name, software, version, product (EOL rule name), eol_date, state
    ("ended" | "ends_soon"), days (negative = days since it ended), source (URL), estimate (bool), note."""
    scope = need(request)
    items = []
    with Session(engine) as db:
        for asset in db.scalars(select(Asset).where(Asset.org_id == scope.org_id).order_by(Asset.name)):
            for row in asset_status(db, asset)["eol"]:
                items.append({"asset_id": asset.id, "asset_name": asset.name, "software": row["software"],
                              "version": row["version"], "product": row["name"], "eol_date": row["eol_date"],
                              "state": row["state"], "days": row["days"], "source": row["source"],
                              "estimate": row["estimate"], "note": row["note"]})
    items.sort(key=lambda i: (i["days"], i["asset_name"]))
    return {"items": items}
