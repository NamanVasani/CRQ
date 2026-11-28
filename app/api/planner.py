"""Budget planner API (S7-T3).

GET /api/planner/options          the org's fix options, and what can be fixed (counted CVEs per asset, controls)
PUT /api/planner/options          [{"name", "cost_inr", "fixes": [{"asset_id", "cve_id"}], "controls": [...]}] (analyst)
GET /api/planner/plan?budget=…    the best set within the budget, ₹ spent → ₹ risk reduced, with assumptions
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth.scope import need
from app.db.session import engine
from app.inventory.validation import parse_amount
from app.risk import controls as control_model
from app.risk import planner
from app.risk.settings import read_settings, write_setting
from app.risk.snapshot import collect_inputs

router = APIRouter(prefix="/api/planner")


def stored_options(db, org_id):
    return read_settings(db, org_id, "planner:").get("options", [])


def choices(inputs):
    return {"cves": [{"asset_id": item["id"], "asset_name": item["name"], "cve_id": cve, "label": label}
                     for item in inputs["assets"] for cve, label in sorted(item["cves"].items())],
            "controls": [{"key": key, "question": spec["question"]} for key, spec in control_model.CONTROLS.items()]}


@router.get("/options")
def options(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return {"options": stored_options(db, scope.org_id), "choices": choices(collect_inputs(db, scope.org_id))}


@router.put("/options")
def save_options(request: Request, items: list = Body(...)):
    scope = need(request, "analyst")
    with Session(engine) as db:
        clean, errors = planner.check_options(items, collect_inputs(db, scope.org_id))
        if errors:
            return JSONResponse({"ok": False, "errors": errors}, status_code=422)
        old = stored_options(db, scope.org_id)
        write_setting(db, scope.org_id, planner.SETTING_KEY, clean or None)
        db.commit()
    from app.services import audit
    audit.record(scope, "planner.options", f"{len(clean)} option(s)", {"before": old, "after": clean})
    return {"ok": True, "options": clean}


@router.get("/plan")
def make_plan(request: Request, budget: str = ""):
    scope = need(request)
    errors = []
    amount = parse_amount("budget", budget, errors)
    if amount is None:
        return JSONResponse({"ok": False, "errors": errors or ["enter a budget in ₹"]}, status_code=422)
    with Session(engine) as db:
        inputs = collect_inputs(db, scope.org_id)
        saved = stored_options(db, scope.org_id)
        # Options may refer to CVEs that are fixed or gone since they were saved: drop just those parts.
        clean, _ = planner.check_options([{**o, "fixes": [f for f in o["fixes"] if f["asset_id"] in
                                                         {a["id"] for a in inputs["assets"] if f["cve_id"] in a["cves"]}]}
                                          for o in saved], inputs)
    if not clean:
        return JSONResponse({"ok": False, "errors": ["add at least one fix option first"]}, status_code=422)
    return {"ok": True, **planner.plan(inputs, clean, round(amount))}
