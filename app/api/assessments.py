"""Assessments API (S4-T4): save a frozen snapshot, list the history, open one, re-check one.

POST /api/assessments            {"seed": 1, "iterations": 10000 or 100000} (both optional) → a new snapshot
GET  /api/assessments            newest first (summary only)
GET  /api/assessments/{id}       one snapshot with all its inputs and results
GET  /api/assessments/{id}/verify  re-runs it from its own stored inputs: same numbers?
There is no PUT or DELETE: snapshots are never changed.
"""
from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import ITERATIONS
from app.db.models import Assessment
from app.db.session import engine
from app.risk import snapshot

router = APIRouter(prefix="/api/assessments")


@router.post("")
def create_assessment(data: dict = Body(default={})):
    data = data if isinstance(data, dict) else {}
    seed, iterations = data.get("seed", snapshot.DEFAULT_SEED), data.get("iterations", ITERATIONS)
    errors = snapshot.check_options(seed, iterations)
    if errors:
        return JSONResponse({"ok": False, "errors": errors}, status_code=422)
    with Session(engine) as db:
        return JSONResponse({"ok": True, **snapshot.save_snapshot(db, seed, iterations)}, status_code=201)


@router.get("")
def assessments():
    with Session(engine) as db:
        return {"assessments": snapshot.list_snapshots(db)}


@router.get("/{assessment_id}")
def assessment(assessment_id: int):
    with Session(engine) as db:
        row = db.get(Assessment, assessment_id)
        return snapshot.snapshot_view(row, full=True) if row else JSONResponse({"error": "assessment not found"}, status_code=404)


@router.get("/{assessment_id}/verify")
def verify(assessment_id: int):
    with Session(engine) as db:
        row = db.get(Assessment, assessment_id)
        if row is None:
            return JSONResponse({"error": "assessment not found"}, status_code=404)
        same_model = row.model_version == snapshot.MODEL_VERSION
        return {"id": row.id, "reproducible": snapshot.verify_snapshot(row), "same_model_version": same_model,
                "model_version": row.model_version, "current_model_version": snapshot.MODEL_VERSION}
