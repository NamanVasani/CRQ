"""fix-8 finding 8: a missed nightly refresh (the Mac slept at 03:15) is caught up at start-up, in the background,
only when the data is older than a day, and never twice at once."""
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.db.models import Job
from app.services import refresh


@pytest.fixture
def runs(empty_db, monkeypatch):
    """The refresh steps replaced by one that counts (and can be held open to test "never twice")."""
    calls, gate = [], threading.Event()
    gate.set()

    def step():
        calls.append(threading.current_thread().name)
        gate.wait(5)
        return []
    monkeypatch.setattr(refresh, "STEPS", [("fake", step)])
    monkeypatch.setenv("CRQ_CATCH_UP_DELAY", "0")
    return calls, gate


def add_job(db_engine, hours_ago, status="ok"):
    when = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
    with Session(db_engine) as db:
        db.add(Job(name=refresh.JOB_NAME, trigger="schedule", started_at=when, finished_at=None if status == "running" else when,
                   status=status))
        db.commit()


def test_case9_startup_with_an_old_refresh_runs_one(runs, empty_db):
    calls, _ = runs
    add_job(empty_db, 30)
    assert refresh.refresh_now("startup", only_if_stale=True) == []
    assert len(calls) == 1
    assert refresh.refresh_now("startup", only_if_stale=True) == [] and len(calls) == 1   # now fresh: nothing


def test_case9_startup_with_no_refresh_ever_runs_one(runs):
    calls, _ = runs
    refresh.refresh_now("startup", only_if_stale=True)
    assert len(calls) == 1


def test_case9_startup_with_a_fresh_refresh_does_nothing(runs, empty_db):
    calls, _ = runs
    add_job(empty_db, 3)
    add_job(empty_db, 1, status="failed")   # a failed try does not count as fresh data, but an ok one 3 h ago does
    assert refresh.refresh_now("startup", only_if_stale=True) == []
    assert calls == []


def test_case9_two_quick_starts_never_run_two_refreshes(runs, empty_db):
    calls, gate = runs
    gate.clear()   # the first refresh is held open
    first = threading.Thread(target=refresh.catch_up, kwargs={"trigger": "startup"})
    first.start()
    for _ in range(100):
        if calls:
            break
        threading.Event().wait(0.02)
    assert refresh.catch_up("startup") is None   # same process: the lock says no
    gate.set()
    first.join(5)
    assert len(calls) == 1


def test_case9_a_running_job_in_another_process_blocks_a_second(runs, empty_db):
    calls, _ = runs
    add_job(empty_db, 30)
    add_job(empty_db, 0.1, status="running")   # another CRQ process started one 6 minutes ago
    assert refresh.catch_up("startup") is None and calls == []
    with Session(empty_db) as db:
        db.query(Job).filter(Job.status == "running").update({"started_at": (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()})
        db.commit()
    assert refresh.catch_up("startup") is not None and len(calls) == 1   # a "running" row 5 h old is a dead process


def test_startup_does_not_wait_for_the_refresh():
    """The start-up refresh runs in the live loop's background thread (asyncio.to_thread), never in the lifespan."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    assert 'refresh_now, "startup", only_if_stale=True' in (root / "app/api/live.py").read_text()
    assert "asyncio.create_task(live.live_feed_loop())" in (root / "app/main.py").read_text()


def test_the_scheduler_checks_every_hour_for_a_missed_night(monkeypatch):
    monkeypatch.setenv("CRQ_SCHEDULER", "on")
    scheduler = refresh.start_scheduler()
    try:
        assert {job.id for job in scheduler.get_jobs()} == {refresh.JOB_NAME, f"{refresh.JOB_NAME}-catch-up"}
    finally:
        scheduler.shutdown(wait=False)
