"""Findings API (S3-T6): every finding with its evidence, and why some software can't be checked."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import engine
from app.intel.findings import get_finding, label_counts, list_findings, software_statuses

router = APIRouter()


@router.get("/api/findings")
def findings(asset_id: str | None = None, include_not_affected: bool = False):
    """Findings, worst first. not_affected ones are left out unless include_not_affected=true."""
    with Session(engine) as db:
        return {"counts": label_counts(db), "findings": list_findings(db, asset_id, include_not_affected),
                "software": software_statuses(db)}


@router.get("/api/findings/{finding_id}")
def finding(finding_id: int):
    with Session(engine) as db:
        found = get_finding(db, finding_id)
    return found if found else JSONResponse({"error": "finding not found"}, status_code=404)
