"""HTTP routes: the dashboard page, the dashboard JSON API and the health check.

Health (S1-T11): /health/live, /health/ready (503 when the database is not ready) and
/health/feeds. The old /health is kept; its "ok" is true only when the database is ready and
every threat-data source is fresh.
"""
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse

from app.auth.scope import need
from app.config import WEB_DIR
from app.services.assessment import dashboard_payload
from app.services.health import feed_health, liveness, readiness
from app.services.refresh import recent_jobs
from app.state import poll_status

router = APIRouter()


@router.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(WEB_DIR / "index.html")


@router.get("/api/dashboard")
def dashboard_api(request: Request):
    return dashboard_payload(need(request).org_id)


@router.get("/health")
def health():
    ready, database = readiness()
    feeds = feed_health()
    return {"ok": ready and feeds["status"] == "ok", **poll_status, "database": database, "feeds": feeds["status"]}


@router.get("/health/live")
def health_live():
    return liveness()


@router.get("/health/ready")
def health_ready():
    ready, details = readiness()
    return JSONResponse({"status": "ready" if ready else "not ready", **details}, status_code=200 if ready else 503)


@router.get("/health/feeds")
def health_feeds():
    return feed_health()


@router.get("/api/jobs")
def jobs():
    """The last 20 background job runs (S3-T2): start, end, result and reason for failure."""
    return {"jobs": recent_jobs()}
