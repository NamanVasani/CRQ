# S1-T2 · Database migrations with Alembic — evidence

- **Date:** 2026-11-22 · **Branch:** `s1-t2-migrations` · **Done by:** Claude
- **Goal:** replace `create_all` (which can only create tables) with numbered Alembic migrations, so future table changes are safe. A copy of the original DB must migrate with no data loss.

## What changed

| File | Change |
|---|---|
| `requirements.txt` | added `alembic>=1.13,<2` |
| `requirements-lock.txt` | rebuilt in a **clean venv** from `requirements.txt` only, so test tools are no longer listed (25 runtime packages; adds alembic 1.20.1, Mako 1.4.3, MarkupSafe 3.0.4; PyYAML 6.0.3 → 6.0.4). `.venv` was synced to it (0 mismatches). |
| `alembic.ini`, `migrations/env.py` | Alembic set up for CRQ: uses `app.config.DATABASE_URL` and `Base.metadata`; `render_as_batch=True` (SQLite-safe table changes); doesn't replace the app's logging when run from the app |
| `migrations/versions/0001_baseline_schema.py` | generated with `--autogenerate` against an empty DB. It matches the real DB schema column for column (assets 16, cve_intel 6, all NOT NULL, same PKs) |
| `app/db/migrate.py` | `run_migrations()`: empty DB → create; demo DB without history → **stamp 0001** (no data touched); partial DB → clear error |
| `app/db/seed.py` | `create_all` replaced by `run_migrations()` |
| `tests/test_migrations.py` | 6 new tests |
| `ARCHITECTURE.md`, `docs/STAGE1_GUIDE.md` | docs updated |

## Checks

| Check | Expected | Actual |
|---|---|---|
| pytest | all pass | **12 passed** (6 new) ✅ |
| Empty DB → migrate | tables + version 0001 | ✅ |
| Migration vs models (`compare_metadata`) | no differences | `[]` ✅ |
| Drift detector really works: drop `flags` on a scratch DB | difference reported | `add_column flags` reported ✅ |
| Demo-style DB with 11 + 5 rows → migrate | stamped 0001, rows kept | ✅ |
| Migrate twice | safe | ✅ |
| Partial DB | error | `RuntimeError` ✅ |
| Downgrade to base, upgrade again | works | ✅ |
| **Copy of the original DB** (`backups/…/evergreen.exact-copy.db`) → migrate | no data loss | data fingerprint identical (`d9b81a8fe554411c`), integrity `ok`, version `0001`, 11 assets / 5 CVEs, table schema identical ✅ |
| App startup on a DB copy | stamps, serves, logs intact | log: "stamping revision 0001"; `/`, `/api/dashboard`, `/health` 200; 11 assets; app and access logs present; 0 tracebacks ✅ |
| Real `evergreen.db` during this task | untouched | SHA-256 unchanged ✅ |

## Effect on your real database

The next time you run `.venv/bin/python run.py`, the app adds one small table, `alembic_version` (value `0001`), to `evergreen.db`. No existing table or row changes. The Stage 0 backup remains as a fallback.

## Tools used

| Tool | What it is | Used for |
|---|---|---|
| **Alembic** | Free database migration tool for SQLAlchemy | `init`, `revision --autogenerate`, `stamp`, `upgrade`, `downgrade`, `compare_metadata` |
| **SQLAlchemy** | Python database library | table definitions; inspecting tables in tests |
| **SQLite / `sqlite3` CLI** | File-based database and its terminal tool | reading the real schema (read-only), integrity check, row counts, test copies |
| **pip + venv** | Python package installer + isolated environments | installing Alembic; a clean temporary venv to build a runtime-only lock file |
| **pytest** (`tmp_path`) | Test tool; `tmp_path` gives each test a temporary folder | 6 migration tests on throwaway databases |
| **Uvicorn + curl** | App server + terminal web client | live startup check on a DB copy |
| **shasum** | File/data fingerprint (SHA-256) | proving data identical and the real DB untouched |
| **Git + GitHub CLI (`gh`)** | Version control + GitHub from the terminal | branch, commit, PR #3, review, merge |
