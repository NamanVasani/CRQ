"""Customer UI v2 API (V2-P1 onwards): plain answers for small-business owners.

GET  /api/v2/summary              Dashboard "Am I safe?": risk level, ₹ expected loss, 3 cards
GET  /api/v2/profile              the business profile (turnover band) and the band choices
PUT  /api/v2/profile              {"turnover_band": key or null} (analyst)
GET  /api/v2/business/questions   the My Business wizard: questions, pick-lists, loss sizes
POST /api/v2/business/wizard      {"answers": {...}, "losses": {...}} → self-reported assets (analyst)
Every route reads and changes only the logged-in user's organisation; changes are in the audit log.
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth.scope import need
from app.customer import business, profile, summary
from app.db.session import engine
from app.risk.settings import read_settings, write_setting
from app.services import audit
from app.services.assessment import recalculate_risk

router = APIRouter(prefix="/api/v2")


@router.get("/summary")
def dashboard_summary(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return summary.summary(db, scope.org_id)


def profile_view(db, org_id):
    return {"turnover_band": read_settings(db, org_id, profile.PREFIX).get("turnover_band"), "bands": profile.bands()}


@router.get("/profile")
def get_profile(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return profile_view(db, scope.org_id)


@router.put("/profile")
def set_profile(request: Request, data: dict = Body(...)):
    scope = need(request, "analyst")
    band = data.get("turnover_band")
    if band is not None and band not in profile.TURNOVER_BANDS:
        return JSONResponse({"ok": False, "errors": ["choose one of the turnover bands"]}, status_code=422)
    with Session(engine) as db:
        write_setting(db, scope.org_id, profile.PREFIX + "turnover_band", band)
        db.commit()
        view = profile_view(db, scope.org_id)
    audit.record(scope, "profile.change", "turnover band", {"turnover_band": band})
    return {"ok": True, **view}


@router.get("/business/questions")
def business_questions(request: Request):
    need(request)
    return business.public_questions()


@router.post("/business/wizard")
def business_wizard(request: Request, data: dict = Body(...)):
    scope = need(request, "analyst")
    with Session(engine) as db:
        result = business.apply_wizard(db, scope.org_id, data)
        if result["created"]:
            recalculate_risk(db)
    if result["created"]:
        audit.record(scope, "business.wizard", ", ".join(result["created"])[:200],
                     {"answers": data.get("answers"), "losses": data.get("losses")})
    return JSONResponse(result, status_code=200 if result["ok"] else 422)
