"""S1-T11: health checks tell the truth.

/health/live: the program answers. /health/ready: the database works and is fully migrated (503 if not).
/health/feeds: each threat-data source is ok, stale, partial, failed or never fetched.
/health (kept for old monitors): ok only when the database is ready AND every feed is fresh.
Route functions are called directly (no network); feeds are stand-ins.
"""
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, pool, text

import app.api.routes as routes
import app.services.assessment as assessment


def offline_feeds(cve_ids, known=()):
    return {}, None, {}, {"epss": ["EPSS: offline"], "kev": ["KEV: offline"],
                          "nvd": [f"NVD {cve}: offline" for cve in cve_ids]}


def body(response):
    return json.loads(response.body) if hasattr(response, "body") else response


def test_health_old_endpoint_is_honest_when_feeds_fail(stored_db, monkeypatch):
    monkeypatch.setattr(assessment, "collect_live_intel", offline_feeds)
    errors = assessment.refresh_risk()
    monkeypatch.setattr(routes, "poll_status", {"state": "degraded", "last_poll": None, "errors": errors})
    assert body(routes.health())["ok"] is False   # used to say ok: true whatever happened


def test_health_old_endpoint_ok_when_everything_works(stored_db, monkeypatch):
    monkeypatch.setattr(routes, "poll_status", {"state": "live", "last_poll": None, "errors": []})
    assert body(routes.health())["ok"] is True


def test_health_live_always_answers():
    import app.services.health as health
    assert health.liveness() == {"status": "alive"}


def test_health_ready_when_database_is_migrated(stored_db):
    import app.services.health as health
    ready, details = health.readiness()
    assert ready and details["database"] == "ok" and details["schema"] == "current"
    assert routes.health_ready().status_code == 200


def test_health_not_ready_without_tables(tmp_path, monkeypatch):
    import app.services.health as health
    empty = create_engine(f"sqlite:///{tmp_path / 'empty.db'}", poolclass=pool.NullPool)
    monkeypatch.setattr(health, "engine", empty)
    ready, details = health.readiness()
    assert not ready and details["schema"] != "current"
    response = routes.health_ready()
    assert response.status_code == 503 and body(response)["status"] == "not ready"


def test_health_not_ready_when_schema_is_behind(stored_db):
    import app.services.health as health
    with stored_db.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = '0001'"))
    ready, details = health.readiness()
    assert not ready and "0001" in details["schema"]


def test_health_feeds_ok_after_a_good_refresh(stored_db):
    import app.services.health as health
    report = health.feed_health()
    assert report["status"] == "ok"
    assert {source: feed["status"] for source, feed in report["feeds"].items()} == {"epss": "ok", "kev": "ok", "nvd": "ok"}


def test_health_feeds_failed_shows_degraded(stored_db, monkeypatch):
    import app.services.health as health
    monkeypatch.setattr(assessment, "collect_live_intel", offline_feeds)
    assessment.refresh_risk()
    report = health.feed_health()
    assert report["status"] == "degraded"
    assert report["feeds"]["epss"]["status"] == "failed"
    assert "offline" in report["feeds"]["epss"]["error"]


def test_health_feeds_old_data_is_stale(stored_db, monkeypatch):
    import app.services.health as health
    three_days_ago = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    with stored_db.begin() as conn:
        conn.execute(text("UPDATE feed_status SET last_success_at = :t"), {"t": three_days_ago})
    report = health.feed_health()
    assert report["status"] == "degraded"
    assert all(feed["status"] == "stale" for feed in report["feeds"].values())
    assert all(feed["age_hours"] >= 71 for feed in report["feeds"].values())
