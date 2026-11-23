# S1-T11 evidence: honest health check

**Date:** 23 November 2026 · **Branch:** `s1-t11-health` · **PR:** #12

## The problem, shown before the change

`tests/test_health.py` (9 tests) on the old code: **8 failed, 1 passed**. The one that shows the problem:
```
after a refresh where EPSS, KEV and NVD all failed:   /health  ->  "ok": True      (assert True is False)
```
The other 7 failed because the new checks did not exist; "ok when everything works" passed (guard).

## What changed

| File | Change |
|---|---|
| `app/services/health.py` (new) | `liveness`; `readiness` (database answers `SELECT 1` and its Alembic revision equals the newest); `feed_health` (per source, with `age_hours`; `ok` older than 48 h becomes `stale`; overall `ok` only if every source is `ok`) |
| `app/api/routes.py` | New `/health/live`, `/health/ready` (HTTP **503** when not ready), `/health/feeds`; `/health` kept, with `ok` = database ready **and** feeds ok, plus `database` and `feeds` fields |
| `app/config.py` | `FEED_STALE_AFTER_HOURS = 48` |
| `tests/test_health.py`, `tests/conftest.py`, `tests/test_structure.py` | 9 tests; the shared test database also covers the health module; API path list updated |
| Docs | `ARCHITECTURE.md`, `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` |

## Checks

| Check | Result |
|---|---|
| Full suite | **68 passed** |
| `-k health` | 9 passed: honest `/health` after failures; ok when all works; live; ready; not ready without tables (503); not ready when the schema is behind (shows "at 0001, expected 0003"); feeds ok / failed / stale after 3 days |
| Live, normal internet (copy of the real database, Unix socket) | `/health` ok **true**; live 200; ready 200 (`schema: current`); feeds ok, age 0.0 h |
| Live, "Wi-Fi off" (downloads sent to a dead proxy so they fail) | `/health` ok **false**, state `degraded`; live 200; ready 200 (the database is fine); feeds **failed**, no successful download yet |

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| FastAPI `JSONResponse` | Sends JSON with a chosen HTTP status code | `/health/ready` answers 503 when not ready |
| Alembic `MigrationContext` | Reads which migration a database is at | Readiness: is the schema current? |
| HTTP status codes | 200 = OK, 503 = "service unavailable" | What monitoring tools and load balancers look at |
| `https_proxy` environment variable | Tells Python's downloader to go through a proxy; a dead one makes every download fail | Simulated "Wi-Fi off" without touching the real Wi-Fi |
| Uvicorn `--uds` + curl | App on a private socket; terminal web requests with status codes | Live checks without using port 8002 |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #12, check, merge |
