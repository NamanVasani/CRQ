# Evergreen Cyber Risk Quantification Demo

> **Product direction:** see [PRODUCT_PLAN.md](PRODUCT_PLAN.md) for the target architecture and the staged ₹0 build plan.
>
> This document describes the existing demo. For the proposed complete local application, ₹0 service budget, phased implementation and verification gates, see [COMPLETION_PLAN.md](COMPLETION_PLAN.md). Review evidence is in [docs/VERIFICATION.md](docs/VERIFICATION.md).

> **Read this first (updated in S9-T6, November 2026).** Sections 1–8 below describe the **original one-day demo**
> (amounts in US dollars, no log-in). CRQ has since become a ₹-based product with log-in, organisations, an inventory,
> findings, an ML model, a planner, reports, alerts and local AI. For the current picture start with
> [README.md](README.md), [docs/INSTALL.md](docs/INSTALL.md), [docs/USER_GUIDE.md](docs/USER_GUIDE.md),
> [docs/methodology.md](docs/methodology.md) and [PRODUCT_PLAN.md](PRODUCT_PLAN.md). Packaging (Stage 9) is summarised
> in section 9 at the end of this file.

## 1. Overview

This project is a real-time cyber risk quantification demo for the fictional Evergreen Infotech Solutions. It demonstrates how technical exposure can be expressed as estimated annual loss in US dollars rather than only as Low, Medium, or High ratings. It is intentionally scoped as a single-day demo, not a production risk platform.

## 2. Architecture

- **Web application:** FastAPI serves `index.html`, JSON endpoints, health endpoints, and the WebSocket endpoint. Health (since S1-T11): `/health/live` (running), `/health/ready` (HTTP 503 unless the database answers and is fully migrated), `/health/feeds` (per-source freshness), and the old `/health`, whose `ok` is true only when the database is ready and every feed is `ok`.
- **Browser updates:** The page loads an initial snapshot with `GET /api/dashboard`, then receives pushed updates through the `/ws` WebSocket; it reconnects two seconds after a disconnect. The server sends to a copy of the browser list, to all browsers at once, with a `WEBSOCKET_SEND_TIMEOUT_SECONDS` (5 s) limit each; a browser that fails or is too slow is dropped and its connection closed, and every connection is removed from the list however it ends (since S1-T10).
- **Data mode:** `DATA_MODE=real` (default) or `DATA_MODE=demo`, read from the environment at startup. Real mode never runs simulated events. Demo mode runs them on a separate database and only in memory (see Synthetic/simulated data).
- **Persistence:** SQLAlchemy stores asset, threat-intelligence, risk and curve data in SQLite. Real mode uses `sqlite:///evergreen.db` by default (`DATABASE_URL` overrides it). Demo mode uses `data/demo.db` (`DEMO_DATABASE_URL` overrides it); the app refuses to start if the demo database is the same file as the real one.
- **Background work:** A FastAPI lifespan task fetches live intelligence once at startup and calculates the baseline. In demo mode it then runs repeating synthetic drift/event sessions, broadcasting each update.

```text
assets.json ───────────────┐
EPSS + CISA KEV + NVD ────┼─> main.py risk engine ─> SQLAlchemy/SQLite
demo mode only:                         │                    │
seeded simulation (memory)─> overlay ───┴─ dashboard payload <┘
                                                  │
                                      HTTP snapshot + WebSocket pushes
                                                  │
                                           index.html in browser
```

## 3. Risk methodology

Plain-language explanation with a worked example: [docs/methodology.md](docs/methodology.md).

`quantify_risk(asset, intel, risk_multiplier=1.0)` implements a compact FAIR-based model:

- **Threat Event Frequency (`tef`):** starts from `criticality_tier`: `critical = 1.2`, `high = 0.6`, and `medium = 0.2`. It is multiplied by `1.5` when `internet_facing` is true, by `2.5` when any associated CVE is in KEV, and by `risk_multiplier` (normally `1.0`, increased by simulated events).
- **Vulnerability (`vulnerability`):** combines associated EPSS scores as `1 - product(1 - score)`, then clips the result to `[0.01, 0.95]`. The `0.01` floor therefore also applies to assets with no associated CVEs.
- **Loss Event Frequency (`lef`):** `tef * vulnerability`.
- **CVSS:** read from NVD by version, newest first (4.0, 3.1, 3.0, 2.0), preferring NVD's own ("Primary") score; stored with `cvss_version`. A missing score is `NULL` (unknown), never 0 (since S1-T8, migration 0002).
- **Loss Magnitude:** `severity_scale = 0.75 + max(known CVSS, default=5.0) / 20`, and `impact = business_impact_usd * severity_scale`. Primary loss uses a PERT distribution with `(low, likely, high) = (0.25, 1.0, 2.5) * impact`; secondary loss uses `(0.1, 0.4, 1.2) * impact`. Annual loss is `Poisson(lef) * (primary + secondary)`. PERT accepts only finite amounts of 0 or more with `low <= likely <= high` (a `ValueError` otherwise); when all three are equal it returns that exact amount, so a business impact of 0 gives zero loss. A negative or non-finite `business_impact_usd` is rejected (since S1-T5).

Each calculation runs `ITERATIONS = 10_000` Monte Carlo samples. The stored outputs are mean annual loss expectancy (`ale`), `p50`, `p95`, and an 11-point loss-exceedance curve based on loss percentiles from 0 through 100 in steps of 10.

- **Duplicates and order:** each CVE counts once, and the list is sorted before use, so repeating or reordering CVEs cannot change results (since S1-T6).
- **Company totals:** `aggregate_ale` is the sum of asset ALEs (averages add up). `aggregate_p50`, `aggregate_p95` and `portfolio_curve` come from adding every asset's loss inside each simulated year and then taking percentiles (`portfolio_summary`, since S1-T7). P95 values are never added: the old sum gave $42.9M for the demo company instead of $31.2M. Assets are treated as independent.
- **Demo drift** scales an asset's whole loss distribution (ALE, P50, P95 and curve together), so the curve always matches the numbers (since S1-T7).

## 4. Data sources

### Real live sources actually called

- **FIRST EPSS:** `https://api.first.org/data/v1/epss`, queried with a comma-separated `cve` parameter; supplies EPSS probabilities.
- **CISA Known Exploited Vulnerabilities:** `https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json`; supplies KEV membership and `dateAdded`.
- **NVD CVE API 2.0:** `https://services.nvd.nist.gov/rest/json/cves/2.0`, queried once per CVE with `cveId`; supplies the first available CVSS v3.1, v3.0, or v2 base score.

These feeds are fetched during startup risk refresh. A failed source is logged and reported through `poll_status`; existing database values are retained where available. Since S1-T9 the `feed_status` table (migration 0003) stores, per source, `status` (`ok`, `partial`, `failed`; no row = never tried), `attempted_at`, `last_success_at` and `error`; a CVE's `updated_at` only moves when new data arrived for it, and `poll_status.last_poll` is the time of the last refresh attempt (pushing the dashboard no longer changes it). The dashboard payload has `feeds`, and the page shows the real age of each source's data.

### Synthetic/simulated data (demo mode only)

- Simulated values are kept only in memory (`app.state.demo_overlay`) and shown on the dashboard on top of the stored values. The simulation reads the database but never writes to it, so a simulated EPSS jump or KEV flag can never be saved as real intelligence (bug R07, fixed in S1-T3). The dashboard payload includes `data_mode`, and the page shows a "DEMO DATA" label in demo mode.

- `assets.json` supplies the fictional asset registry, business impacts, software, and CVE associations.
- `build_session_plan` creates sessions lasting 210–270 seconds, drift updates every random 2–3 seconds, and anomaly events with exponentially distributed gaps averaging `EVENT_MEAN_SECONDS = 22.5`.
- Events are selected from 14 fixed templates covering CVE/EPSS/KEV activity and synthetic transfer, authentication, database, payment, endpoint, storage, CRM, and file-encryption anomalies. Their risk factor is sampled from `[1.16, 1.29)`; if the first recalculation is below a 12% ALE increase, the code adjusts the multiplier toward that minimum and recalculates once.
- The live generator uses `LIVE_SEED = 42`, and its saved initial state is restored before every session. The session plan is therefore reproducible and each cycle replays the same relative timeline and random details for the same ordered assets. Wall-clock timestamps and the baseline derived from current live intelligence can still differ. Monte Carlo results are also deterministic for the same asset, intelligence values, and risk multiplier because their seed is derived from a SHA-256 fingerprint of those inputs.

## 5. File structure

| File | Actual role |
|---|---|
| `assets.json` | Seed registry for 11 fictional assets, including business impact, exposure, software versions, and CVE IDs. |
| `evergreen.db` | SQLite database containing the `assets` and `cve_intel` tables; currently stores 11 assets and five CVE records. |
| `main.py` | One-line entry point (`from app.main import app`) kept so `run.py` ("main:app") is unchanged. |
| `app/main.py` | Builds the FastAPI app: logging, lifespan (seed + live loop), router registration. |
| `app/config.py` | Paths, `DATA_MODE` and the database it selects (`DATABASE_URL` / `DEMO_DATABASE_URL`), feed URLs, `ITERATIONS`, seeds and timing constants. |
| `app/state.py` | Process-wide live state (WebSocket clients, poll status, sequence/cycle, seeded RNG, in-memory demo overlay). |
| `app/clock.py` | `utcnow()` helper. |
| `app/db/` | `models.py` (Asset, CVEIntel, `asset_cves`: distinct CVE IDs, sorted), `session.py` (engine), `migrate.py` (run Alembic migrations; stamp databases created by the original demo), `seed.py` (migrate, then load `assets.json` into an empty database). |
| `alembic.ini`, `migrations/` | Alembic settings and numbered schema migrations (`0001_baseline_schema.py` = the original two tables; `0002` adds `cvss_version` and turns stored CVSS 0.0, which meant "not found", into NULL; `0003` adds `feed_status`). |
| `app/intel/feeds.py` | EPSS, CISA KEV and NVD clients and `collect_live_intel`. |
| `app/risk/engine.py` | `pert`, `simulate_annual_losses` (10,000 simulated years per asset), `summarize_losses` (ALE, P50, P95, curve), `quantify_risk`, and `portfolio_summary` (adds the losses inside each simulated year). |
| `app/services/health.py` | `liveness`, `readiness` (database answers and is at the newest migration) and `feed_health` (per source ok / stale after `FEED_STALE_AFTER_HOURS` = 48 / partial / failed / never). |
| `app/services/assessment.py` | `refresh_risk` and `dashboard_payload` (shows demo overlay values when a demo session is running; reports `data_mode`). |
| `app/demo/simulation.py` | Synthetic drift/event session plan (demo mode only); writes simulated values to the in-memory overlay, never to the database. |
| `app/api/routes.py` / `app/api/live.py` | HTTP routes (`/`, `/api/dashboard`, `/health`) / live loop, broadcaster and `/ws`. |
| `app/web/index.html` | Single-page dashboard markup, styling, Chart.js trend rendering, initial API fetch, and WebSocket client. |
| `requirements.txt` | Runtime dependency bounds for FastAPI, NumPy, SQLAlchemy, and Uvicorn with standard extras. |
| `tests/test_risk.py` | Assert-based checks for risk outputs and repeatability/variable spacing of the seeded session plan. |
| `tests/test_local_port.py` | Checks that the launcher always uses 127.0.0.1:8002. |
| `pytest.ini` | Test settings: tests live in `tests/`; backups and environments are skipped. |
| `requirements-lock.txt` / `requirements-dev.txt` | Exact runtime versions (Python 3.12) / developer tools (pytest, Hypothesis). |

## 6. Frontend

Redesigned in S1-T12. Plain HTML, CSS and JavaScript; every file is served by CRQ itself from `app/web/static/` (no CDN), so the page works offline and no outside service learns when it is opened.

- **Files:** `app/web/index.html` (layout), `static/css/crq.css` (hand-written theme: light by default, dark automatically when the computer is in dark mode; no flashing animations; motion off under "reduce motion"), `static/js/dashboard.js` (rendering, charts, WebSocket), `static/vendor/chart.umd.js` (Chart.js 4.4.7 from the npm registry, integrity checked) with `chart.js-LICENSE.md` (MIT).
- **Top bar:** company, "DEMO DATA" badge in demo mode, connection/refresh status (Live, Degraded, Reconnecting).
- **Threat data strip:** EPSS, KEV and NVD with the real age of their last successful download, marked when failed, partly failed or older than 48 h.
- **Key figures:** expected loss per year (company ALE), bad year (company P95), typical year (company P50), highest-risk asset.
- **Charts:** expected loss over time (latest 90 updates) and the company loss exceedance curve ("chance of a yearly loss above an amount").
- **Assets table:** name, type, tier and internet exposure; each CVE with KEV mark, EPSS and CVSS (with version); expected loss per year; bad year; active alerts.
- **Alerts panel:** demo events, newest first, new ones highlighted without flashing; in real mode it says that simulated events never appear.

Text from the server is inserted with `textContent`, never as HTML.

## 7. Running the project

From the project root:

```bash
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python run.py                     # real mode (default): no simulated events
DATA_MODE=demo .venv/bin/python run.py      # demo mode: simulated events on data/demo.db
```

Open `http://127.0.0.1:8002/`. Startup applies database migrations (an existing demo database is stamped at revision 0001 the first time, then upgraded to the newest revision), seeds `assets.json` only when the asset table is empty, and fetches threat intelligence. Demo mode then starts the simulation loop.

The tests in `tests/` check the TEF/vulnerability/LEF calculation and output shape for a known case, deterministic session-plan generation with non-fixed drift/event spacing, the fixed launcher port, the package structure, database migrations, and that demo events never change stored data. `tests/test_risk_properties.py` holds Hypothesis property tests for the risk maths; they were written before the fixes for R01, R02, R03, R06 and R08 (S1-T4) and all pass since S1-T7. Run them with pytest:

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -v
```

## 8. Known limitations

- Company P50/P95 and curve re-simulate every asset on each dashboard update (about 6 ms for 11 assets); storing the simulated years is planned for the Stage 4 risk engine so that this scales to many assets.
- One FastAPI process owns in-memory clients, sequence state, and simulation state; it is not designed for multiple workers or horizontal scaling.
- There is no authentication or authorization on the page, API, health endpoints, or WebSocket.
- SQLite and synchronous database sessions are demo-scale choices, not a production persistence design. (Schema changes go through Alembic migrations since S1-T2.)
- External threat feeds refresh only once at startup (a scheduled refresh is planned in S3-T2). In demo mode, later “live” movement and anomaly flags are synthetic, not newly observed telemetry.
- Each demo simulation cycle resets to the startup baseline and repeats the same seeded scenario.

## 9. Packaging, CI and the public demo (Stage 9)

- **Local:** `.venv/bin/python run.py` → `127.0.0.1:8002` with auto-reload (unchanged).
- **Docker:** `Dockerfile` (Python 3.12 slim, non-root user `crq`, read-only code, health check on `/health/ready`) and
  `docker-compose.yml` (`127.0.0.1:8002` only, volume `crq-data` → `/data` for the database, backups and threat data;
  `.env` read at start, never in the image). Ollama on the host is reachable as `host.docker.internal` inside the container only.
- **CI:** `.github/workflows/ci.yml`: ruff lint → all tests with Chromium (none may be skipped) → Docker build + health
  check; on main the image is published privately to `ghcr.io/namanvasani/crq`.
- **Public demo:** `CRQ_PUBLIC_DEMO=on` (only with `DATA_MODE=demo`): shared visitor log-in, risky changes switched off,
  nightly reset (`python -m app.demo.reset`); `deploy/demo/` runs it behind Caddy (HTTPS). Guide: `docs/deploy/ORACLE_DEMO.md`.
- **Error reports:** `app/monitoring.py`, Sentry, off unless `SENTRY_DSN` is set; personal data removed before sending.
- **Landing page:** static files in `site/`, published from a separate public repo.
