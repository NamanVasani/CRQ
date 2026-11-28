"""S3-T2: the daily refresh job records every run (start, end, result, reason) in the jobs table.

No internet: the steps are replaced by stand-ins. The real timer is checked without waiting a day.
"""
import app.services.refresh as refresh
from app.api import routes


def test_jobs_successful_run_is_recorded(stored_db, monkeypatch):
    monkeypatch.setattr(refresh, "STEPS", [("scores", refresh.step_scores)])
    job_id = refresh.run_refresh_job("schedule")
    job = refresh.recent_jobs()[0]
    assert job["id"] == job_id and job["status"] == "ok" and job["error"] is None
    assert job["trigger"] == "schedule" and job["started_at"] <= job["finished_at"]
    assert job["detail"] == {"scores": "ok"}


def test_jobs_failed_run_keeps_its_reason(stored_db, monkeypatch):
    def broken():
        raise RuntimeError("NVD answered 503 four times")
    monkeypatch.setattr(refresh, "STEPS", [("scores", broken)])
    refresh.run_refresh_job()
    job = refresh.recent_jobs()[0]
    assert job["status"] == "failed"
    assert "NVD answered 503 four times" in job["error"] and job["finished_at"]


def test_jobs_one_broken_step_does_not_stop_the_others(stored_db, monkeypatch):
    ran = []
    def broken():
        raise ValueError("bad data")
    monkeypatch.setattr(refresh, "STEPS", [("ranges", broken), ("scores", lambda: ran.append(1) or ["KEV: offline"])])
    assert refresh.refresh_now("startup") == ["ranges: ranges crashed: bad data", "scores: KEV: offline"]
    job = refresh.recent_jobs()[0]
    assert ran == [1] and job["status"] == "partial"
    assert job["detail"] == {"ranges": "crashed", "scores": "1 problem(s)"}


def test_jobs_dashboard_and_api_show_the_last_refresh(stored_db, monkeypatch):
    import app.services.assessment as assessment
    assert assessment.dashboard_payload(1)["last_refresh"] is None
    monkeypatch.setattr(refresh, "STEPS", [("scores", lambda: ["EPSS: timed out"])])
    refresh.run_refresh_job()
    shown = assessment.dashboard_payload(1)["last_refresh"]
    assert shown["status"] == "partial" and "EPSS: timed out" in shown["error"]
    assert routes.jobs()["jobs"][0]["id"] == shown["id"]


def test_jobs_scheduler_runs_daily_in_india_time(monkeypatch):
    monkeypatch.setenv("CRQ_SCHEDULER", "on")
    scheduler = refresh.start_scheduler()
    try:
        job = scheduler.get_job(refresh.JOB_NAME)
        assert str(job.trigger) == f"cron[hour='{refresh.REFRESH_HOUR}', minute='{refresh.REFRESH_MINUTE}']"
        assert str(job.trigger.timezone) == "Asia/Kolkata"
        assert job.coalesce and job.max_instances == 1 and job.misfire_grace_time == refresh.GRACE_SECONDS
        first, second = job.next_run_time, job.trigger.get_next_fire_time(job.next_run_time, job.next_run_time)
        assert (second - first).total_seconds() == 24 * 3600   # once a day
    finally:
        scheduler.shutdown(wait=False)


def test_jobs_scheduler_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("CRQ_SCHEDULER", "off")
    assert refresh.start_scheduler() is None
