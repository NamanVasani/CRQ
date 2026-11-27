# S4-T4 evidence: assessments as frozen snapshots

**Date:** 27 November 2026 · **Branch:** `s4-t4-snapshots`

## What was built

- **Migration 0011:** a new `assessments` table. Each row stores:

| Column | What it holds |
|---|---|
| `inputs` | every value the run used: assets (tier, exposure, ₹ loss range, λ override, counted CVEs with their labels), the EPSS/CVSS/KEV of those CVEs, scenario choices, control answers and factors |
| `input_hash` | SHA-256 fingerprint of `inputs` (same inputs → same fingerprint) |
| `seed`, `iterations` | the random-number setup (default seed 1, 10,000 or 100,000 years) |
| `model_version` | `crq-engine-v2 (lambda-v1, scenarios-v1, controls-v1)` |
| `data_dates` | each feed's last successful download, newest CVE update, newest range data date |
| `results` | per asset, CVE total, each scenario, and everything together (ALE, P50, P95) |

- **Never changed, enforced twice:** the app refuses (`FrozenSnapshotError`) and the **database itself** refuses: two SQLite triggers abort any `UPDATE` or `DELETE` on the table. There is no edit or delete API.
- **`app/risk/snapshot.py`:** results are computed **from the stored inputs alone**, never from the live database, so any snapshot can be re-run later and checked number for number.
- **API:** `POST /api/assessments` (new snapshot), `GET /api/assessments` (history, newest first), `GET /api/assessments/{id}` (all inputs and results), `GET /api/assessments/{id}/verify` (re-run → `reproducible: true`, and says if it was made by an older model version).
- **Dashboard:** an **Assessment history** card with "Save a snapshot now" and a **Re-check** button per snapshot.
- The engine got optional `seed` and `iterations` settings; when left at their defaults, today's dashboard numbers are byte-for-byte unchanged.

Note: the dashboard's live numbers use the engine's everyday seeds, while a snapshot uses seed 1, so the two can differ by the normal random wobble (S4-T5 measures it and shows it as ±).

## Screenshot

![History with two snapshots; the older one re-checked](S4-T4-snapshots.png)

## Checks

```
.venv/bin/python -m pytest -v -k snapshot   → 9 passed (7 in tests/test_snapshots.py, browser test, migration 0011)
.venv/bin/python -m pytest -q               → 287 passed
```

What the tests prove: two runs on the same inputs and seed have the same fingerprint and identical results; another seed gives other results; after controls change and an asset is deleted, the old snapshot is returned exactly as saved; an edit or delete is refused by the app **and** by raw SQL; re-running a snapshot from its own inputs matches even after the live inputs changed.

## Understand it: why must an old report never change, even after we fix a bug?

Because people already acted on it: a budget was approved, a board was told "₹20 lakh". If the old report silently changed, nobody could see what they knew at the time or prove why they decided. A bug fix makes a **new** snapshot with a new model version; comparing the two shows exactly what the fix changed.

## Waiting for Naman

- After restarting CRQ on 8002 (it runs migration 0011; back up `evergreen.db` first), click "Save a snapshot now" once to start your real history.
