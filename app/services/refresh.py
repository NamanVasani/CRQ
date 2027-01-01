"""The daily threat-data refresh job and its timer (S3-T2).

run_refresh_job() runs every refresh step in order and writes one row to the `jobs` table:
start, end, result and, when something went wrong, the reason. A step that raises does not stop
the others; the run is then "partial" (some steps worked) or "failed" (none did).

The timer is APScheduler's BackgroundScheduler (free, runs inside CRQ, no extra service). It fires
once a day at REFRESH_HOUR:REFRESH_MINUTE India time. If CRQ was asleep at that moment, the run
happens when it wakes (within the grace time), and missed runs are merged into one (coalesce).
Set CRQ_SCHEDULER=off to switch the timer off (tests never start it).

fix-8: a missed night (the Mac slept at 03:15) is caught up: at start, and every hour while CRQ runs, a refresh starts
in the background when the last successful one is older than STALE_HOURS. A fresh refresh means nothing is done.
Never two at once: one lock inside CRQ, and a "running" job younger than RUNNING_HOURS (another CRQ process, e.g. two
quick restarts) makes a new run wait for the next check.
"""
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import LOGGER_NAME
from app.db.models import Job
from app.services import assessment

log = logging.getLogger(LOGGER_NAME)

JOB_NAME = "threat-data-refresh"
REFRESH_HOUR = int(os.getenv("CRQ_REFRESH_HOUR", "3"))
REFRESH_MINUTE = int(os.getenv("CRQ_REFRESH_MINUTE", "15"))
TIMEZONE = "Asia/Kolkata"
GRACE_SECONDS = 6 * 3600
MAX_ERROR_LENGTH = 2000
STALE_HOURS = 24          # fix-8: older than this → catch up
RUNNING_HOURS = 2         # a "running" job younger than this is taken as really running (in this or another process)
CATCH_UP_CHECK_MINUTES = 60
SUCCESS = ("ok", "partial")
_lock = threading.Lock()
_stopping = threading.Event()   # set when CRQ shuts down: a waiting catch-up gives up at once


def stop_waiting():
    _stopping.set()


def catch_up_delay():
    """Seconds to wait after start-up before a catch-up refresh (CRQ_CATCH_UP_DELAY, default 30)."""
    try:
        return max(0.0, float(os.getenv("CRQ_CATCH_UP_DELAY", "30")))
    except ValueError:
        return 30.0


def inventory_cpes(db):
    """NVD product names (CPE prefixes) of the software in the inventory, every name of each product (S3-T5, C5)."""
    from app.intel.lookup import wanted_cpes
    return sorted(wanted_cpes(db))


def step_ranges():
    """Download (or reuse the cached copy of) every CVE NVD lists for each product in the
    inventory, and load the affected version ranges (S3-T3). Returns error messages."""
    from app.intel import adapters
    from app.intel.ranges import load_product
    errors = []
    with Session(_engine()) as db:
        for cpe in inventory_cpes(db):
            try:
                result = adapters.nvd_product(cpe)
            except adapters.FeedError as exc:
                errors.append(f"NVD {cpe}: {exc}")
                continue
            if result.from_cache:
                errors.append(f"NVD {cpe}: {result.error} (used the copy saved at {result.fetched_at})")
            load_product(db, cpe, result.data)
            db.commit()
    return errors


def step_advisories():
    """Download Ubuntu / Debian advisories (OSV.dev) for distro packages on assets that say which
    Ubuntu or Debian release they run, and load their package ranges (S3-T7). Returns error messages."""
    from app.db.models import Software, asset_software
    from app.intel import adapters, distro
    from app.intel.findings import asset_systems
    from app.intel.names import match
    from app.intel.ranges import load_osv
    errors = []
    with Session(_engine()) as db:
        systems = asset_systems(db)
        wanted = set()
        for asset_id, vendor, product, version in db.execute(
                select(asset_software.c.asset_id, Software.vendor, Software.product, Software.version)
                .join(Software, Software.id == asset_software.c.software_id)):
            found = match(vendor, product)
            ecosystem = distro.osv_ecosystem(*systems[asset_id]) if asset_id in systems else None
            if found and ecosystem and distro.distro_of(version) in ("ubuntu", "debian"):
                wanted.add((ecosystem, distro.deb_package(found.entry_id, found.product)))
        for ecosystem, package in sorted(wanted):
            try:
                result = adapters.osv_query(ecosystem, package)
            except adapters.FeedError as exc:
                errors.append(f"OSV {ecosystem} {package}: {exc}")
                continue
            if result.from_cache:
                errors.append(f"OSV {ecosystem} {package}: {result.error} (used the copy saved at {result.fetched_at})")
            for record in result.data.get("vulns") or []:
                load_osv(db, record)
            db.commit()
    return errors


def step_scores():
    """EPSS, KEV and CVSS for the CVEs in use, then the risk maths. Returns error messages."""
    return assessment.refresh_risk()


def step_alerts():
    """S8-T1: today's KEV list (saved by "scores") minus yesterday's → one alert per matching org."""
    from app.services.alerts import run_kev_alerts
    return run_kev_alerts()["errors"]


def step_certin():
    """CERT-In (Govt. of India) vulnerability notes: the new ones, then "Act today" alerts (app.intel.certin).
    Never raises: when the site is down or its layout changed, the old notes stay and feed_status says so."""
    from app.intel import certin
    return certin.run()["errors"]


def step_send():
    """S8-T2: send the alerts that are due by Telegram / e-mail (each one once per channel)."""
    from app.services.delivery import deliver_pending
    return deliver_pending()["errors"]


# (name, function) in order. Findings (S3-T6) are rebuilt inside "scores", before the risk maths;
# "alerts" (S8-T1) runs after them, so it matches the new KEV entries against the fresh findings; "send" (S8-T2) then delivers them.
STEPS = [("ranges", step_ranges), ("advisories", step_advisories), ("scores", step_scores), ("alerts", step_alerts),
         ("certin", step_certin), ("send", step_send)]


def _engine():
    return assessment.engine


def _ago(stamp, now):
    try:
        when = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    return now - (when if when.tzinfo else when.replace(tzinfo=timezone.utc))


def running_elsewhere(db, now=None):
    """fix-8: a refresh job is "running" and started less than RUNNING_HOURS ago (here or in another CRQ process)."""
    now = now or datetime.now(timezone.utc)
    for job in db.scalars(select(Job).where(Job.name == JOB_NAME, Job.status == "running")):
        age = _ago(job.started_at, now)
        if age is not None and age < timedelta(hours=RUNNING_HOURS):
            return True
    return False


def last_success(db):
    """When the newest successful (ok or partial) refresh finished, or None."""
    job = db.scalars(select(Job).where(Job.name == JOB_NAME, Job.status.in_(SUCCESS), Job.finished_at.is_not(None))
                     .order_by(Job.id.desc()).limit(1)).first()
    return job.finished_at if job else None


def is_stale(now=None):
    """fix-8: True when no refresh has worked in the last STALE_HOURS (or ever)."""
    now = now or datetime.now(timezone.utc)
    with Session(_engine()) as db:
        age = _ago(last_success(db), now)
    return age is None or age > timedelta(hours=STALE_HOURS)


def run_refresh_job(trigger="schedule"):
    """Run every step once and record the run. Returns the finished Job's id, or None when another refresh is
    already running (fix-8: never two at once)."""
    if not _lock.acquire(blocking=False):
        log.info("Threat-data refresh (%s) skipped: another one is running in CRQ", trigger)
        return None
    try:
        with Session(_engine()) as db:
            if running_elsewhere(db):
                log.info("Threat-data refresh (%s) skipped: another one started less than %d h ago", trigger, RUNNING_HOURS)
                return None
        return _run_refresh_job(trigger)
    finally:
        _lock.release()


def catch_up(trigger="catch-up", delay=0.0):
    """fix-8: refresh when the last successful refresh is older than STALE_HOURS (after delay seconds); else nothing.
    Returns the job id, or None when nothing was run."""
    if not is_stale():
        return None
    if delay:
        if _stopping.wait(delay) or not is_stale():   # shutting down, or another process caught up meanwhile
            return None
    log.info("Threat data is older than %d h (missed nightly refresh?): refreshing now", STALE_HOURS)
    return run_refresh_job(trigger)


def _run_refresh_job(trigger):
    with Session(_engine()) as db:
        job = Job(name=JOB_NAME, trigger=trigger, started_at=utcnow(), status="running")
        db.add(job)
        db.commit()
        job_id = job.id
    problems, worked, detail = [], 0, {}
    for name, step in STEPS:
        try:
            errors = step() or []
        except Exception as exc:   # one broken step must not hide the others
            log.exception("Refresh step %s failed", name)
            errors = [f"{name} crashed: {exc}"]
            detail[name] = "crashed"
        else:
            detail[name] = "ok" if not errors else f"{len(errors)} problem(s)"
            worked += 1
        problems += [f"{name}: {message}" for message in errors]
    status = "ok" if not problems else ("failed" if worked == 0 else "partial")
    with Session(_engine()) as db:
        job = db.get(Job, job_id)
        job.finished_at, job.status = utcnow(), status
        job.error = "; ".join(problems)[:MAX_ERROR_LENGTH] or None
        job.detail = json.dumps(detail)
        db.commit()
    log.info("Threat-data refresh (%s) finished: %s", trigger, status)
    return job_id


def refresh_now(trigger="startup", only_if_stale=False):
    """Run the refresh job now and return its problems as a list (empty when everything worked).
    fix-8: only_if_stale (start-up): only when the last successful refresh is older than STALE_HOURS, after a short
    pause so start-up is never slowed; a fresh refresh, or one already running, means nothing is done."""
    job_id = catch_up(trigger, catch_up_delay()) if only_if_stale else run_refresh_job(trigger)
    if job_id is None:
        return []
    with Session(_engine()) as db:
        error = db.get(Job, job_id).error
    return error.split("; ") if error else []


def job_view(job):
    return {"id": job.id, "name": job.name, "trigger": job.trigger, "started_at": job.started_at,
            "finished_at": job.finished_at, "status": job.status, "error": job.error,
            "detail": json.loads(job.detail) if job.detail else {}}


def recent_jobs(limit=20):
    with Session(_engine()) as db:
        return [job_view(job) for job in db.scalars(select(Job).order_by(Job.id.desc()).limit(limit))]


def last_refresh(db):
    job = db.scalars(select(Job).where(Job.name == JOB_NAME).order_by(Job.id.desc()).limit(1)).first()
    return job_view(job) if job else None


def scheduler_enabled():
    return os.getenv("CRQ_SCHEDULER", "on").strip().lower() not in ("off", "0", "false", "no")


def start_scheduler():
    """Start the daily timer (or return None when switched off)."""
    if not scheduler_enabled():
        log.info("CRQ_SCHEDULER=off: the daily refresh timer is not started")
        return None
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger

    from app.intel import lookup, scores

    scheduler = BackgroundScheduler(timezone=TIMEZONE)
    scheduler.add_job(run_refresh_job, CronTrigger(hour=REFRESH_HOUR, minute=REFRESH_MINUTE, timezone=TIMEZONE),
                      id=JOB_NAME, kwargs={"trigger": "schedule"}, coalesce=True, max_instances=1,
                      misfire_grace_time=GRACE_SECONDS, replace_existing=True)
    # fix-8: the Mac may sleep through 03:15 (and past the grace time): check every hour and catch up when stale
    scheduler.add_job(catch_up, "interval", minutes=CATCH_UP_CHECK_MINUTES, id=f"{JOB_NAME}-catch-up",
                      kwargs={"trigger": "catch-up"}, coalesce=True, max_instances=1, replace_existing=True)
    if lookup.queue_enabled():   # C2, C3: lists and scores that could not be downloaded are tried again every hour
        scheduler.add_job(scores.resume, "interval", minutes=CATCH_UP_CHECK_MINUTES, id=f"{JOB_NAME}-missing",
                          coalesce=True, max_instances=1, replace_existing=True)
    scheduler.start()
    log.info("Daily threat-data refresh scheduled at %02d:%02d %s", REFRESH_HOUR, REFRESH_MINUTE, TIMEZONE)
    return scheduler
