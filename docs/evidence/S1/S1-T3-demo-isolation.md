# S1-T3 evidence: separate demo data from real data (fixes R07)

**Date:** 23 November 2026 · **Branch:** `s1-t3-demo-isolation` · **PR:** #4

## The bug (R07), measured before the fix

A test was written first and run against the old code. It built a temporary database (fixed
threat intel, no internet), ran one demo session and compared every stored column.
It **failed**, as expected. One session changed these stored values:

| Stored value | Change made by fake demo events |
|---|---|
| EPSS of CVE-2023-34362 (MOVEit) | 0.20 → **0.271** (fake) |
| KEV flag of CVE-2021-44228 (Log4Shell) | No → **Yes** (fake) |
| ALE of assets | changed on **all 11** assets |
| Saved fake alerts (`flags`) | on **5** assets |

### Leftover fake data already in the handed-over database

A read-only check of `evergreen.db` (SHA-256 `b6f38ca3…`, identical to the 19 Nov backup
`evergreen.exact-copy.db`) found **3 assets with saved fake alerts** from demo cycle 1347
(EIS-DB-01, EIS-MAIL-01, EIS-VPN-01) and simulated ALE values. The old app had been stopped
in the middle of a demo session, so the fakes were never rolled back. The threat-intel table
matched the backup and showed no leaked values.
The real file was not changed during this task; the first real-mode run cleans it (proven on a copy below).

## What changed

| File | Change |
|---|---|
| `app/config.py` | `DATA_MODE` = `real` (default) or `demo`. `resolve_database_url` picks `DATABASE_URL` (real) or `DEMO_DATABASE_URL` (default `data/demo.db`), refuses unknown modes, and refuses a demo database that is the same file as the real one (also when spelled differently). |
| `app/state.py` | `demo_overlay`: in-memory simulated asset values and intel. Empty in real mode. |
| `app/demo/simulation.py` | `reset_session`, `apply_drift`, `apply_event` change only `demo_overlay`. The module reads the database but has no commit, add or setattr on stored rows. |
| `app/services/assessment.py` | `dashboard_payload` shows overlay values while a demo session runs and adds `data_mode` to the payload. |
| `app/api/live.py` | Real mode: one refresh, one push, then stop (no simulation). Demo mode: the same session loop as before (`demo_sessions`). |
| `app/db/session.py` | Creates the database folder (e.g. `data/`) when needed. |
| `app/web/index.html` | Amber "DEMO DATA · simulated events, not real threat activity" label, hidden unless `data_mode` is `demo`. |
| `tests/test_demo_isolation.py` | 10 new tests (below). |
| `ARCHITECTURE.md`, `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` | Data modes documented; S1-T3 marked done; an outdated "no migrations" line corrected. |

## Checks

| Check | Result |
|---|---|
| R07 test on the **old** code | **Failed** (stored data changed): proves the bug is real |
| Full test suite on the new code | **22 passed** (12 earlier + 10 new) |
| Test suite with `DATA_MODE=demo` set | 22 passed |
| `pytest -k demo` | 11 passed (the 10 new tests + the S1-T2 test `test_demo_database_is_adopted_without_data_loss`) |
| **Old vs new demo, frame by frame** (backup DB copies, internet blocked, 1 full session + 25 steps of a second) | **141 / 141 dashboard frames identical** (all numbers, curves, alerts and order; timestamps excluded). Old code changed stored data: **True**. New code: **False** |
| Live run, real mode, port 8002, on a copy of `evergreen.db` | Feeds OK (`state: live`, no errors); `data_mode: real`; **0 alerts**; aggregate ALE unchanged over 12 s; 0 "LIVE EVENT" log lines; the **3 leaked fake alerts cleared**; copy stamped `0001` |
| Live run, demo mode, port 8002, default `data/demo.db` | `data/` folder created; `data_mode: demo`; **4 fake alerts on screen** after ~35 s; stored data fingerprint **unchanged** (`f7b16978…` before and after); 0 stored alerts; badge element present |
| Real `evergreen.db` after all checks | SHA-256 `b6f38ca3…`, **unchanged** |

The test `data/demo.db` was deleted afterwards (the folder did not exist before).

### New tests (`tests/test_demo_isolation.py`)

1. `test_demo_events_never_change_stored_data`: R07; every column of every stored row is identical after a demo session.
2. `test_demo_events_still_show_on_the_dashboard`: the dashboard shows the fake EPSS 0.271 and KEV flag, while the database keeps 0.20 and No.
3. `test_each_demo_session_starts_from_the_stored_values`: a new session has no alerts and the stored numbers.
4. `test_dashboard_reports_the_data_mode`.
5. `test_real_mode_never_runs_the_demo_simulation`.
6. `test_demo_mode_runs_the_demo_simulation`.
7. `test_data_mode_picks_the_database`.
8. `test_demo_mode_refuses_the_real_database`: same URL, and the same file spelled differently.
9. `test_unknown_data_mode_is_refused`.
10. `test_dashboard_page_has_a_demo_label`.

All of them run on temporary databases with fixed intel: no internet, no real database.

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| pytest (`monkeypatch`, `tmp_path`) | Python testing tool; `monkeypatch` temporarily swaps a setting or function during one test, `tmp_path` gives a throwaway folder | Pointed the app at temporary databases, replaced the internet feeds with fixed values, forced real/demo mode in tests |
| SQLAlchemy | Python library for databases | Reading every stored column to detect any change |
| sqlite3 (`-readonly`) | SQLite's terminal tool; `-readonly` makes writing impossible | Checked the real database for leaked fake alerts without risk |
| shasum (SHA-256) | Makes a fingerprint of a file or data | Proved the real database and the demo database's stored data did not change |
| git archive | Exports a clean copy of a branch's files | Got the old code from `main` to compare old and new demo frame by frame |
| Uvicorn + curl / urllib | Runs the web app / fetches web addresses from the terminal or Python | Live runs in real and demo mode on port 8002 |
| lsof | Lists which program uses a network port | Confirmed port 8002 was free before and after the live runs |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #4, review, merge |
