"""Findings API (S3-T6): every finding with its evidence, and why some software can't be checked."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth.scope import need

from app.db.session import engine
from app.intel.findings import get_finding, label_counts, list_findings, software_statuses

router = APIRouter()


@router.get("/api/findings")
def findings(request: Request, asset_id: str | None = None, include_not_affected: bool = False):
    """The org's findings, worst first. not_affected ones are left out unless include_not_affected=true."""
    scope = need(request)
    with Session(engine) as db:
        return {"counts": label_counts(db, scope.org_id), "findings": list_findings(db, scope.org_id, asset_id, include_not_affected),
                "software": software_statuses(db, scope.org_id)}


@router.get("/api/findings/{finding_id}")
def finding(request: Request, finding_id: int):
    scope = need(request)
    with Session(engine) as db:
        found = get_finding(db, scope.org_id, finding_id)
    return found if found else JSONResponse({"error": "finding not found"}, status_code=404)
