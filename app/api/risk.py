"""Risk engine v2 API (Stage 4).

S4-T2: non-CVE scenarios (GET /api/risk/scenarios), the user's values for one scenario
(PUT /api/risk/scenarios/{key}, any of lambda / loss_low / loss_likely / loss_high) and going back
to the labelled defaults (DELETE /api/risk/scenarios/{key}).

S4-T3: the controls questionnaire (GET /api/risk/controls) and its answers and factors
(PUT, {"answers": {"mfa": true}, "factors": {"mfa.stolen_credentials": 0.2 or null}}).

S4-T7: "explain this number" (GET /api/risk/explain?kind=…&ref=…&field=…): inputs → formula → result.

S4-T1: the λ rule (GET /api/risk/lambda-rule), one asset's λ with every step
(GET /api/risk/lambda/{asset_id}) and the user's override (PUT, {"value": number or null, "reason": text}).

RISK-T4: shared-incident groups (GET /api/risk/shared) and the owner's group strengths
(PUT /api/risk/shared, {"product": 0..1, "network": 0..1}; null = back to the default).

S7-T2: everything is per organisation; changes need the analyst or owner role.
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.scope import need
from app.db.models import CVEIntel, asset_cve_labels
from app.inventory.editing import org_asset
from app.db.session import engine
from app.risk import scenarios as scenario_model
from app.risk import shared as shared_model
from app import mlscore
from app.risk.lambda_rule import RULE, asset_lambda, check_override
from app.risk.settings import read_settings, write_setting
from app.risk import controls as control_model
from app.risk import explain as explainer
from app.services import audit
from app.services.assessment import load_controls, recalculate_risk

router = APIRouter(prefix="/api/risk")


@router.get("/lambda-rule")
def lambda_rule():
    return RULE | {"crq_model": {"mode": mlscore.mode(), "used_in_lambda": mlscore.lambda_used(),
                                 "note": "S6-T7: optional λ input, off by default. " + mlscore.LAMBDA_NOTE}}


def lambda_view(db, asset):
    intel = mlscore.for_lambda({row.cve_id: row for row in db.scalars(select(CVEIntel))})
    return {"asset_id": asset.id, "asset_name": asset.name,
            **asset_lambda(asset, asset_cve_labels(asset), intel, controls=load_controls(db, asset.org_id).get("cve"))}


@router.get("/lambda/{asset_id}")
def asset_lambda_api(request: Request, asset_id: str):
    scope = need(request)
    with Session(engine) as db:
        asset = org_asset(db, scope.org_id, asset_id)
        return lambda_view(db, asset) if asset else JSONResponse({"error": "asset not found"}, status_code=404)


@router.put("/lambda/{asset_id}")
def set_lambda_override(request: Request, asset_id: str, data: dict = Body(...)):
    """Set ({"value": 0.5, "reason": "…"}) or clear ({"value": null}) the user's λ for one asset."""
    scope = need(request, "analyst")
    if not isinstance(data, dict):
        return JSONResponse({"ok": False, "errors": ["send a JSON object"]}, status_code=422)
    try:
        value = check_override(data.get("value"))
    except ValueError as problem:
        return JSONResponse({"ok": False, "errors": [str(problem)]}, status_code=422)
    reason = str(data.get("reason") or "").strip()[:500] or None
    with Session(engine) as db:
        asset = org_asset(db, scope.org_id, asset_id)
        if asset is None:
            return JSONResponse({"ok": False, "errors": ["asset not found"]}, status_code=404)
        old = asset.lambda_override
        asset.lambda_override, asset.lambda_override_reason = value, reason if value is not None else None
        db.commit()
        recalculate_risk(db, org_id=scope.org_id)
        audit.record(scope, "lambda.override", f"{asset.name} ({asset_id})", {"lambda": [old, value], "reason": reason})
        return {"ok": True, **lambda_view(db, org_asset(db, scope.org_id, asset_id))}


def scenario_view(db, org_id):
    from app.customer import profile
    return scenario_model.scenario_results(read_settings(db, org_id, scenario_model.PREFIX), load_controls(db, org_id),
                                           loss_cap=profile.loss_cap(profile.org_profile(db, org_id)),   # RISK-T3
                                           scale=scenario_model.org_scale(db, org_id))   # R1-B


@router.get("/scenarios")
def scenarios(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return scenario_view(db, scope.org_id)


@router.put("/scenarios/{key}")
def set_scenario(request: Request, key: str, data: dict = Body(...)):
    scope = need(request, "analyst")
    if key not in scenario_model.SCENARIOS:
        return JSONResponse({"ok": False, "errors": ["scenario not found"]}, status_code=404)
    clean, errors = scenario_model.check_override(data)
    with Session(engine) as db:
        merged = {**read_settings(db, scope.org_id, scenario_model.PREFIX).get(key, {}), **clean}
        errors = errors or scenario_model.check_order(
            scenario_model.scenario_inputs(key, merged, scenario_model.org_scale(db, scope.org_id).get(key)))
        if errors:
            return JSONResponse({"ok": False, "errors": errors}, status_code=422)
        write_setting(db, scope.org_id, scenario_model.PREFIX + key, merged)
        db.commit()
        audit.record(scope, "scenario.change", key, {"values": merged})
        return {"ok": True, **scenario_view(db, scope.org_id)}


@router.delete("/scenarios/{key}")
def reset_scenario(request: Request, key: str):
    scope = need(request, "analyst")
    if key not in scenario_model.SCENARIOS:
        return JSONResponse({"ok": False, "errors": ["scenario not found"]}, status_code=404)
    with Session(engine) as db:
        write_setting(db, scope.org_id, scenario_model.PREFIX + key, None)
        db.commit()
        audit.record(scope, "scenario.reset", key, {"back_to": "labelled defaults"})
        return {"ok": True, **scenario_view(db, scope.org_id)}


def shared_view(db, org_id):
    from app.db.models import Asset
    from app.services.assessment import shared_groups
    rows = db.scalars(select(Asset).where(Asset.org_id == org_id).order_by(Asset.id)).all()
    groups, stored = shared_groups(db, org_id, rows)
    return {"version": shared_model.SHARED_VERSION, "groups": groups, "strength": shared_model.strengths(stored),
            "text": shared_model.describe(groups)}


@router.get("/shared")
def shared(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return shared_view(db, scope.org_id)


@router.put("/shared")
def set_shared(request: Request, data: dict = Body(...)):
    """Change how often one incident reaches a whole group (share of years, 0 to 1); null = back to the default."""
    scope = need(request, "analyst")
    clean, errors = shared_model.check_strength(data)
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    key = shared_model.PREFIX + shared_model.SETTING_KEY
    with Session(engine) as db:
        stored = read_settings(db, scope.org_id, shared_model.PREFIX).get(shared_model.SETTING_KEY, {})
        merged = {kind: value for kind, value in {**stored, **clean}.items() if value is not None}
        write_setting(db, scope.org_id, key, merged or None)
        db.commit()
        audit.record(scope, "shared.change", "shared", {"strength": clean})
        return {"ok": True, **shared_view(db, scope.org_id)}


def controls_view(org_id):
    with Session(engine) as db:
        stored = read_settings(db, org_id, control_model.PREFIX)
        return {**control_model.controls_view(stored), "applied": control_model.control_factors(stored)}


@router.get("/controls")
def controls(request: Request):
    return controls_view(need(request).org_id)


@router.put("/controls")
def set_controls(request: Request, data: dict = Body(...)):
    """Change answers and/or factors; anything not sent stays as it was. A factor of null = back to the default."""
    scope = need(request, "analyst")
    answers, factors, errors = control_model.check_update(data)
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    with Session(engine) as db:
        stored = read_settings(db, scope.org_id, control_model.PREFIX)
        merged_answers = {**stored.get("answers", {}), **answers}
        merged_factors = {key: value for key, value in {**stored.get("factors", {}), **factors}.items() if value is not None}
        write_setting(db, scope.org_id, control_model.PREFIX + "answers", merged_answers or None)
        write_setting(db, scope.org_id, control_model.PREFIX + "factors", merged_factors or None)
        db.commit()
        recalculate_risk(db, org_id=scope.org_id)   # the CVE risk of every asset uses the "cve" factors of its org
    audit.record(scope, "controls.change", "controls", {"answers": answers, "factors": factors})
    return {"ok": True, **controls_view(scope.org_id)}


@router.get("/explain")
def explain(request: Request, kind: str, field: str, ref: str = ""):
    """One ₹ figure explained: kind company / asset / scenario / scenarios / snapshot, ref = its id, field = which number."""
    scope = need(request)
    try:
        return explainer.explain(kind, ref, field, scope.org_id)
    except explainer.NotFound as problem:
        return JSONResponse({"error": str(problem)}, status_code=404)
