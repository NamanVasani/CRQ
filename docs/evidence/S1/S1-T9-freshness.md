# S1-T9 evidence: honest feed freshness (fixes R05, R10)

**Date:** 23 November 2026 · **Branch:** `s1-t9-freshness` · **PR:** #10

## The bugs, shown before the fix

`tests/test_freshness.py` (5 tests) run on the old code: **5 failed**. The two that show the bugs:

```
R05  after a refresh where EPSS, KEV and NVD ALL failed:
     CVE updated_at  '2030-01-01T00:00:00+00:00'  (the refresh time)  !=  '2026-11-23T0…' (the last real data)
R10  one dashboard push with no download:
     last_poll  '2026-11-23T0…'  !=  '2026-11-01T00:00:00+00:00'  (changed anyway)
```
The other three failed because there was nowhere to keep per-source status.

## What changed

| File | Change |
|---|---|
| `app/db/models.py`, `migrations/versions/0003_feed_status.py` | New `feed_status` table: per source `status` (ok / partial / failed), `attempted_at`, `last_success_at`, `error` |
| `app/intel/feeds.py` | `collect_live_intel` reports errors per source; EPSS is `None` when its download failed |
| `app/services/assessment.py` | `refresh_risk` replaces a value (and moves a CVE's `updated_at`) only when new data arrived; `record_feed_status` keeps the old success time on failure; NVD failing for some CVEs is `partial`; `feed_freshness` adds `feeds` to the dashboard payload |
| `app/api/live.py` | `push_dashboard` no longer touches `last_poll`; it is set once per refresh attempt |
| `app/web/index.html` | Status line shows each source's real data age, e.g. "EPSS data from 3 d ago (last refresh failed)", instead of "updated 3s ago" (which was the age of the message, not of the data) |
| Tests | 5 new; the feed stand-ins in `conftest.py`, `test_cvss.py` and `test_risk_properties.py` report errors per source |
| Docs | `ARCHITECTURE.md`, `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` |

## Checks

| Check | Result |
|---|---|
| Full suite | **53 passed** |
| `-k freshness` | 5 passed: failed refresh keeps old dates and records the error; first-ever failure shows "never succeeded"; partial NVD failure is `partial`; a push does not change `last_poll`; the dashboard lists all three sources |
| Live run, demo mode, copy of the real database, on a Unix socket (port 8002 was in use by the dashboard Naman had open) | Copy migrated 0001 → **0003**, 11 assets kept; EPSS, KEV, NVD all `ok` with their success time; **5 pushes in 9 s, `last_poll` unchanged**; no errors in the log |

Note: a brand-new CVE whose EPSS download failed starts at EPSS 0.0 (as before). Treating a missing
EPSS as "unknown" belongs to the threat-intel work in Stage 3.

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| Alembic autogenerate | Drafts a migration from the model change | Migration 0003, reviewed and tidied |
| pytest `monkeypatch` | Swaps a function during a test | Offline / partly-down feed stand-ins; a fixed clock (`utcnow`) so times compare exactly |
| Uvicorn `--uds` + `curl --unix-socket` | Runs the app on a private socket file instead of a network port | Live check without touching port 8002 |
| sqlite3 | SQLite's terminal tool | Checked the copy's revision and row counts |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #10, check, merge |
