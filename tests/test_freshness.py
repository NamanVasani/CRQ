"""S1-T9: a failed download never looks fresh (R05), and only real downloads move "last updated" (R10).

Feeds are replaced by stand-ins (no internet). Times are fixed so they can be compared exactly.
"""
import asyncio

from sqlalchemy import create_engine, pool
from sqlalchemy.orm import Session

import app.api.live as live
import app.db.seed as seed_module
import app.services.assessment as assessment
from app.db.models import CVEIntel
from app.state import demo_overlay

LATER = "2030-01-01T00:00:00+00:00"


def offline_feeds(cve_ids, known=()):
    """Every source failed: no data, only errors."""
    return {}, None, {}, {"epss": ["EPSS: offline"], "kev": ["KEV: offline"],
                          "nvd": [f"NVD {cve}: offline" for cve in cve_ids]}


def nvd_partly_down(cve_ids, known=()):
    """EPSS and KEV worked; NVD answered for every CVE except the first."""
    first, *rest = cve_ids
    return ({cve: 0.3 for cve in cve_ids}, {}, {cve: (8.0, "3.1") for cve in rest},
            {"epss": [], "kev": [], "nvd": [f"NVD {first}: timed out"]})


def feed_rows(engine):
    from app.db.models import FeedStatus
    with Session(engine) as db:
        return {row.source: row for row in db.query(FeedStatus).all()}


def test_freshness_failed_refresh_does_not_look_fresh(stored_db, monkeypatch):
    with Session(stored_db) as db:
        before = db.get(CVEIntel, "CVE-2021-44228").updated_at
    monkeypatch.setattr(assessment, "utcnow", lambda: LATER)
    monkeypatch.setattr(assessment, "collect_live_intel", offline_feeds)
    errors = assessment.refresh_risk()
    assert errors  # the failure is reported
    with Session(stored_db) as db:
        assert db.get(CVEIntel, "CVE-2021-44228").updated_at == before  # R05: no new data, no new date
    feeds = feed_rows(stored_db)
    for source in ("epss", "kev", "nvd"):
        assert feeds[source].status == "failed"
        assert feeds[source].attempted_at == LATER
        assert feeds[source].last_success_at == before   # the old success time is kept
        assert "offline" in feeds[source].error


def test_freshness_first_refresh_failing_has_never_succeeded(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}", poolclass=pool.NullPool)
    for module in (seed_module, assessment):
        monkeypatch.setattr(module, "engine", engine)
    monkeypatch.setitem(demo_overlay, "assets", {})
    monkeypatch.setitem(demo_overlay, "intel", {})
    monkeypatch.setattr(assessment, "collect_live_intel", offline_feeds)
    seed_module.seed_assets(demo=True)
    assessment.refresh_risk()
    feeds = feed_rows(engine)
    assert {source: (row.status, row.last_success_at) for source, row in feeds.items()} == {
        "epss": ("failed", None), "kev": ("failed", None), "nvd": ("failed", None)}
    shown = assessment.dashboard_payload(1)["feeds"]
    assert shown["epss"]["status"] == "failed" and shown["epss"]["last_success_at"] is None
    engine.dispose()


def test_freshness_partial_nvd_failure_is_reported(stored_db, monkeypatch):
    with Session(stored_db) as db:
        before = db.get(CVEIntel, "CVE-2021-26855").updated_at  # first CVE in sorted order
    monkeypatch.setattr(assessment, "utcnow", lambda: LATER)
    monkeypatch.setattr(assessment, "collect_live_intel", nvd_partly_down)
    assessment.refresh_risk()
    feeds = feed_rows(stored_db)
    assert (feeds["epss"].status, feeds["epss"].last_success_at) == ("ok", LATER)
    assert (feeds["nvd"].status, feeds["nvd"].last_success_at) == ("partial", before)
    assert "CVE-2021-26855" in feeds["nvd"].error
    with Session(stored_db) as db:
        assert db.get(CVEIntel, "CVE-2021-26855").updated_at == LATER   # EPSS did arrive for it
        assert db.get(CVEIntel, "CVE-2021-44228").cvss == 8.0


def test_freshness_dashboard_push_does_not_change_last_poll(monkeypatch):
    status = {"state": "live", "last_poll": "2026-11-01T00:00:00+00:00", "errors": []}
    monkeypatch.setattr(live, "poll_status", status)
    monkeypatch.setattr(live, "dashboard_payload", lambda org_id: {})
    monkeypatch.setattr(live, "clients", set())
    asyncio.run(live.push_dashboard())
    assert status["last_poll"] == "2026-11-01T00:00:00+00:00"   # R10: nothing was downloaded


def test_freshness_dashboard_shows_each_feed(stored_db):
    feeds = assessment.dashboard_payload(1)["feeds"]
    assert set(feeds) == {"epss", "kev", "nvd"}
    assert all(feed["status"] == "ok" and feed["last_success_at"] for feed in feeds.values())
