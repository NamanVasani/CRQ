"""Audit log API (S7-T8): GET /api/audit — the organisation's log, newest first. Any role may read it
(an auditor is usually given the viewer role). There is no way to change or delete an entry."""
from fastapi import APIRouter, Request

from app.auth.scope import need
from app.services.audit import entries

router = APIRouter()


@router.get("/api/audit")
def audit_log(request: Request, limit: int = 200, before: int | None = None):
    scope = need(request)
    return {"entries": entries(scope.org_id, max(1, min(limit, 1000)), before), "append_only": True}
