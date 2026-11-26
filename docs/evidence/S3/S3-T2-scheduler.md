# S3-T2 evidence: daily refresh job

**Date:** 27 November 2026 · **Branch:** `s3-t2-daily-refresh`

## What was built

- **New free dependency:** APScheduler 3.11.3 (MIT licence) and its helper tzlocal, pinned in `requirements-lock.txt`.
- **Migration 0006:** a new `jobs` table: `name`, `trigger` (schedule / startup), `started_at`, `finished_at`, `status` (running / ok / partial / failed), `error` (the reason) and `detail` (result per step). Downgrade drops it.
- **`app/services/refresh.py`:**
  - `run_refresh_job()` runs every refresh step in order and writes one `jobs` row. A step that crashes doesn't stop the others; the run becomes `partial` (some worked) or `failed` (none did), and the **reason is saved**.
  - `start_scheduler()` starts a timer inside CRQ that runs the job **once a day at 03:15 India time** (change with `CRQ_REFRESH_HOUR` / `CRQ_REFRESH_MINUTE`). If the laptop was asleep, it runs when it wakes (up to 6 h late), and missed runs are merged into one. `CRQ_SCHEDULER=off` switches it off.
- The startup refresh is now also recorded as a job (trigger `startup`).
- **API:** `GET /api/jobs` lists the last 20 runs.
- **Dashboard:** under the feed chips: "Last refresh: 2 h ago · ok", or "· failed: <reason>" in amber.

## Checks

```
.venv/bin/python -m pytest -v -k jobs   → 7 passed (6 in tests/test_jobs.py + migration 0006)
.venv/bin/python -m pytest -q           → 147 passed
```

Tests: a good run is recorded with start ≤ end; a failed run keeps its reason; one broken step doesn't stop the next (partial); the dashboard and `/api/jobs` show the last run; the timer is a daily cron in Asia/Kolkata (two fire times are exactly 24 h apart), coalesced, one at a time; the timer can be switched off.

## Waiting for Naman

- Restart CRQ on 8002 yourself (I never touch 8002), then see "Last refresh: … · ok" (or the reason) under the threat-data chips. The daily run happens at 03:15 only while CRQ is running.
