# S1-T8 evidence: version-aware CVSS parser (fixes R04)

**Date:** 23 November 2026 · **Branch:** `s1-t8-cvss` · **PR:** #9

## The bug, shown before the fix

New tests read 5 saved NVD answers (`tests/fixtures/nvd/`). On the old code: **7 failed, 1 passed**.

| Sample NVD answer | Old result | Correct |
|---|---|---|
| CVSS **v4.0 only**, 9.3 | **0.0** (R04: read as "harmless") | 9.3, v4.0 |
| v3.1 from NVD (Primary) 6.5 + from the vendor (Secondary) 9.8, plus v2 4.0 | 9.8 (whichever came first) | 6.5, v3.1 |
| v2 only, 7.5 | 7.5, version not stored | 7.5, v2.0 |
| No score yet | **0.0** | unknown (None) |
| CVE not found | **0.0** | unknown (None) |

Storing tests failed too (no `cvss_version` column). The "unknown score in the maths" test passed
already (the engine skipped 0/None); it stays as a guard.

## What changed

| File | Change |
|---|---|
| `app/intel/feeds.py` | New `parse_nvd_cvss`: newest version first (4.0 → 3.1 → 3.0 → 2.0), NVD's own Primary score first within a version, `(None, None)` when there is no score. `fetch_cvss` returns `(score, version)`. |
| `app/db/models.py` | `CVEIntel.cvss` may be NULL (unknown); new `cvss_version` |
| `migrations/versions/0002_cvss_version_and_unknown_score.py` | Adds `cvss_version`, makes `cvss` nullable, and turns stored 0.0 into NULL (the old code stored 0.0 for "no score found"). Downgrade reverses all three. |
| `app/services/assessment.py` | Refresh stores score and version (keeps the old pair when NVD fails for a CVE); dashboard shows `cvss_version` |
| `app/demo/simulation.py` | Demo overlay carries `cvss_version` |
| `app/risk/engine.py` | Only unknown (None) is skipped; a real 0.0 now counts as 0.0 (before, 0.0 was treated as missing) |
| `app/db/migrate.py` | `head_revision()` helper |
| `tests/test_cvss.py`, `tests/fixtures/nvd/*.json` | 9 tests, 5 sample NVD answers |
| `tests/test_migrations.py` | Checks the newest revision instead of 0001; the legacy-database helper now builds the true 0001 schema; new test for 0.0 → NULL and back |
| `tests/conftest.py`, `tests/test_risk_properties.py` | Feed stand-ins return `(score, version)` |

## Checks

| Check | Result |
|---|---|
| Full suite | **48 passed** |
| `-k cvss` | 9 passed |
| Copy of the real `evergreen.db` (at 0001) | Migrated to **0002**; 5 scores and 11 assets kept; versions NULL until refreshed |
| Live NVD refresh on that copy | No errors; every CVE stored with version 3.1 |
| **Score change found** | CVE-2023-4966 (Citrix Bleed): **9.4 → 7.5**. NVD lists 9.4 from Citrix (Secondary) and 7.5 from NVD (Primary); the old code took the first. This choice is documented for review in S1-T13 |
| 66 risk results before and after | 10 changed, all in the test setting with CVSS 0.0 (5 assets with CVEs × 2 multipliers); the rest identical |

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| NVD API 2.0 format | The JSON layout NVD uses for CVE records (`metrics.cvssMetricV40`, `…V31`, `…V30`, `…V2`) | Sample answers and the parser |
| Alembic autogenerate + `batch_alter_table` | Alembic compares models with the database and drafts a migration; batch mode rebuilds a SQLite table safely | Drafted and then reviewed migration 0002 |
| Alembic `ScriptDirectory` | Reads the list of migrations | `head_revision()` for the tests |
| pytest `monkeypatch`, `parametrize`, fixture files | Replace the internet call; one test for several samples | CVSS tests without internet |
| sqlite3, shasum | Database tool, fingerprints | Checked the real database copy |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #9, check, merge |
