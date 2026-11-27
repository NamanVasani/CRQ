"""Risk engine v2 API (Stage 4).

S4-T2: non-CVE scenarios (GET /api/risk/scenarios), the user's values for one scenario
(PUT /api/risk/scenarios/{key}, any of lambda / loss_low / loss_likely / loss_high) and going back
to the labelled defaults (DELETE /api/risk/scenarios/{key}).

S4-T3: the controls questionnaire (GET /api/risk/controls) and its answers and factors
(PUT, {"answers": {"mfa": true}, "factors": {"mfa.stolen_credentials": 0.2 or null}}).

S4-T7: "explain this number" (GET /api/risk/explain?kind=…&ref=…&field=…): inputs → formula → result.

S4-T1: the λ rule (GET /api/risk/lambda-rule), one asset's λ with every step
(GET /api/risk/lambda/{asset_id}) and the user's override (PUT, {"value": number or null, "reason": text}).
"""
from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Asset, CVEIntel, asset_cve_labels
from app.db.session import engine
from app.risk import scenarios as scenario_model
from app import mlscore
from app.risk.lambda_rule import RULE, asset_lambda, check_override
from app.risk.settings import read_settings, write_setting
from app.risk import controls as control_model
from app.risk import explain as explainer
from app.services.assessment import load_controls, recalculate_risk

router = APIRouter(prefix="/api/risk")


@router.get("/lambda-rule")
def lambda_rule():
    return RULE | {"crq_model": {"mode": mlscore.mode(), "used_in_lambda": mlscore.lambda_used(),
                                 "note": "S6-T7: optional λ input, off by default. " + mlscore.LAMBDA_NOTE}}


def lambda_view(db, asset):
    intel = mlscore.for_lambda({row.cve_id: row for row in db.scalars(select(CVEIntel))})
    return {"asset_id": asset.id, "asset_name": asset.name,
            **asset_lambda(asset, asset_cve_labels(asset), intel, controls=load_controls(db).get("cve"))}


@router.get("/lambda/{asset_id}")
def asset_lambda_api(asset_id: str):
    with Session(engine) as db:
        asset = db.get(Asset, asset_id)
        return lambda_view(db, asset) if asset else JSONResponse({"error": "asset not found"}, status_code=404)


@router.put("/lambda/{asset_id}")
def set_lambda_override(asset_id: str, data: dict = Body(...)):
    """Set ({"value": 0.5, "reason": "…"}) or clear ({"value": null}) the user's λ for one asset."""
    if not isinstance(data, dict):
        return JSONResponse({"ok": False, "errors": ["send a JSON object"]}, status_code=422)
    try:
        value = check_override(data.get("value"))
    except ValueError as problem:
        return JSONResponse({"ok": False, "errors": [str(problem)]}, status_code=422)
    reason = str(data.get("reason") or "").strip()[:500] or None
    with Session(engine) as db:
        asset = db.get(Asset, asset_id)
        if asset is None:
            return JSONResponse({"ok": False, "errors": ["asset not found"]}, status_code=404)
        asset.lambda_override, asset.lambda_override_reason = value, reason if value is not None else None
        db.commit()
        recalculate_risk(db)
        return {"ok": True, **lambda_view(db, db.get(Asset, asset_id))}


def scenario_view(db):
    return scenario_model.scenario_results(read_settings(db, scenario_model.PREFIX), load_controls(db))


@router.get("/scenarios")
def scenarios():
    with Session(engine) as db:
        return scenario_view(db)


@router.put("/scenarios/{key}")
def set_scenario(key: str, data: dict = Body(...)):
    if key not in scenario_model.SCENARIOS:
        return JSONResponse({"ok": False, "errors": ["scenario not found"]}, status_code=404)
    clean, errors = scenario_model.check_override(data)
    with Session(engine) as db:
        merged = {**read_settings(db, scenario_model.PREFIX).get(key, {}), **clean}
        errors = errors or scenario_model.check_order(scenario_model.scenario_inputs(key, merged))
        if errors:
            return JSONResponse({"ok": False, "errors": errors}, status_code=422)
        write_setting(db, scenario_model.PREFIX + key, merged)
        db.commit()
        return {"ok": True, **scenario_view(db)}


@router.delete("/scenarios/{key}")
def reset_scenario(key: str):
    if key not in scenario_model.SCENARIOS:
        return JSONResponse({"ok": False, "errors": ["scenario not found"]}, status_code=404)
    with Session(engine) as db:
        write_setting(db, scenario_model.PREFIX + key, None)
        db.commit()
        return {"ok": True, **scenario_view(db)}


@router.get("/controls")
def controls():
    with Session(engine) as db:
        stored = read_settings(db, control_model.PREFIX)
        return {**control_model.controls_view(stored), "applied": control_model.control_factors(stored)}


@router.put("/controls")
def set_controls(data: dict = Body(...)):
    """Change answers and/or factors; anything not sent stays as it was. A factor of null = back to the default."""
    answers, factors, errors = control_model.check_update(data)
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    with Session(engine) as db:
        stored = read_settings(db, control_model.PREFIX)
        merged_answers = {**stored.get("answers", {}), **answers}
        merged_factors = {key: value for key, value in {**stored.get("factors", {}), **factors}.items() if value is not None}
        write_setting(db, control_model.PREFIX + "answers", merged_answers or None)
        write_setting(db, control_model.PREFIX + "factors", merged_factors or None)
        db.commit()
        recalculate_risk(db)   # the CVE risk of every asset uses the "cve" factors
    return {"ok": True, **controls()}


@router.get("/explain")
def explain(kind: str, field: str, ref: str = ""):
    """One ₹ figure explained: kind company / asset / scenario / scenarios / snapshot, ref = its id, field = which number."""
    try:
        return explainer.explain(kind, ref, field)
    except explainer.NotFound as problem:
        return JSONResponse({"error": str(problem)}, status_code=404)
