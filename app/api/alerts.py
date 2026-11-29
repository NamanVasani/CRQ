"""Alerts API (S8-T1): GET /api/alerts — the organisation's alerts, newest first. Any role may read them."""
from fastapi import APIRouter, Request

from app.auth.scope import need
from app.services.alerts import org_alerts

router = APIRouter()


@router.get("/api/alerts")
def alerts(request: Request, limit: int = 100):
    scope = need(request)
    return {"alerts": org_alerts(scope.org_id, max(1, min(limit, 500)))}
