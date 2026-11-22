"""HTTP routes: the dashboard page, the dashboard JSON API and the health check.

Known issue: /health always reports ok=true (made honest in S1-T11).
"""
from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.config import WEB_DIR
from app.services.assessment import dashboard_payload
from app.state import poll_status

router = APIRouter()


@router.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(WEB_DIR / "index.html")


@router.get("/api/dashboard")
def dashboard_api():
    return dashboard_payload()


@router.get("/health")
def health():
    return {"ok": True, **poll_status}
