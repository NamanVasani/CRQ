"""Health checks that tell the truth (S1-T11).

liveness:   the program is running and answering.
readiness:  the database answers and its schema is at the newest migration.
feed_health: per threat-data source: ok, stale (no success for FEED_STALE_AFTER_HOURS),
             partial, failed or never; overall "ok" only when every source is ok.
"""
from datetime import datetime, timezone

from alembic.runtime.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import FEED_STALE_AFTER_HOURS
from app.db.migrate import head_revision
from app.db.session import engine
from app.services.assessment import feed_freshness


def liveness():
    return {"status": "alive"}


def readiness():
    """(ready, details): the database works and is fully migrated."""
    details = {"database": "unknown", "schema": "unknown"}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            details["database"] = "ok"
            current = MigrationContext.configure(conn).get_current_revision()
    except Exception as exc:
        details["database"] = f"error: {exc}"
        return False, details
    head = head_revision()
    details["schema"] = "current" if current == head else f"at {current or 'none'}, expected {head}"
    return details["schema"] == "current", details


def feed_health(now=None):
    """Freshness of each threat-data source, with the age of its last successful download."""
    now = now or datetime.now(timezone.utc)
    try:
        with Session(engine) as db:
            feeds = feed_freshness(db)
    except Exception as exc:
        return {"status": "unknown", "error": str(exc), "feeds": {}}
    for feed in feeds.values():
        age = None
        if feed["last_success_at"]:
            age = (now - datetime.fromisoformat(feed["last_success_at"])).total_seconds() / 3600
        feed["age_hours"] = None if age is None else round(age, 1)
        if feed["status"] == "ok" and age is not None and age > FEED_STALE_AFTER_HOURS:
            feed["status"] = "stale"
    status = "ok" if feeds and all(feed["status"] == "ok" for feed in feeds.values()) else "degraded"
    return {"status": status, "stale_after_hours": FEED_STALE_AFTER_HOURS, "feeds": feeds}
