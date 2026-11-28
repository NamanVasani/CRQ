"""Assessments API (S4-T4): save a frozen snapshot, list the history, open one, re-check one.

POST /api/assessments            {"seed": 1, "iterations": 10000 or 100000} (both optional) → a new snapshot
GET  /api/assessments            newest first (summary only)
GET  /api/assessments/{id}       one snapshot with all its inputs and results
GET  /api/assessments/{id}/verify  re-runs it from its own stored inputs: same numbers?
GET  /api/assessments/compare?old=1&new=2  ₹ change per asset between two snapshots, and why (S7-T5)
There is no PUT or DELETE: snapshots are never changed.
S7-T2: only the user's own organisation's snapshots; saving one needs the analyst or owner role.
"""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth.scope import need
from app.config import ITERATIONS
from app.db.session import engine
from app.risk import snapshot

router = APIRouter(prefix="/api/assessments")


@router.post("")
def create_assessment(request: Request, data: dict = Body(default={})):
    scope = need(request, "analyst")
    data = data if isinstance(data, dict) else {}
    seed, iterations = data.get("seed", snapshot.DEFAULT_SEED), data.get("iterations", ITERATIONS)
    errors = snapshot.check_options(seed, iterations)
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    with Session(engine) as db:
        saved = snapshot.save_snapshot(db, scope.org_id, seed, iterations)
    from app.services import audit
    audit.record(scope, "snapshot.save", f"#{saved['id']}", {"input_hash": saved["input_hash"], "seed": seed, "iterations": iterations,
                                                             "total_ale": saved["total"]["ale"]})
    return JSONResponse({"ok": True, **saved}, status_code=201)


@router.get("")
def assessments(request: Request):
    scope = need(request)
    with Session(engine) as db:
        return {"assessments": snapshot.list_snapshots(db, scope.org_id)}


@router.get("/compare")
def compare_assessments(request: Request, old: int, new: int):
    """S7-T5: "this month vs last month". Both snapshots must belong to the user's org."""
    from app.risk.compare import compare
    scope = need(request)
    with Session(engine) as db:
        rows = [snapshot.get_snapshot(db, scope.org_id, number) for number in (old, new)]
        if None in rows:
            return JSONResponse({"error": "assessment not found"}, status_code=404)
        return compare(*rows)


@router.get("/{assessment_id}")
def assessment(request: Request, assessment_id: int):
    scope = need(request)
    with Session(engine) as db:
        row = snapshot.get_snapshot(db, scope.org_id, assessment_id)
        return snapshot.snapshot_view(row, full=True) if row else JSONResponse({"error": "assessment not found"}, status_code=404)


@router.get("/{assessment_id}/verify")
def verify(request: Request, assessment_id: int):
    scope = need(request)
    with Session(engine) as db:
        row = snapshot.get_snapshot(db, scope.org_id, assessment_id)
        if row is None:
            return JSONResponse({"error": "assessment not found"}, status_code=404)
        same_model = row.model_version == snapshot.MODEL_VERSION
        return {"id": row.id, "reproducible": snapshot.verify_snapshot(row), "same_model_version": same_model,
                "model_version": row.model_version, "current_model_version": snapshot.MODEL_VERSION}
