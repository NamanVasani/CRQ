# CRQ completion plan — ₹0 software and service budget

Reviewed and expanded into task checklists on 7 November 2026. This is a proposed implementation plan based on the current code and offline diagnostic checks. The future phases have not been implemented or passed. Existing application files and `evergreen.db` were preserved.

Open [the interactive local review](docs/CRQ-review.html) in a browser to compare phases, architecture, findings and costs. It is self-contained and makes no network requests. This document is the full specification.

Build CRQ as a **local cyber-risk assessment application for one operator**, using the existing computer, FastAPI, NumPy, SQLAlchemy, SQLite, and a browser. Keep the local address **http://127.0.0.1:8002** and startup command **`.venv/bin/python run.py`**. A modular application in one process is sufficient; no additional hosted services are needed.

The agreed planning scope is local use with optional internet access for public threat feeds, following the user’s acceptance of the ₹0 local plan. A public, always-on, multi-user product would require a separate deployment and security design; it cannot be promised to have zero total cost indefinitely.

## What “complete” means

The operator can import or edit assets, review data quality, create documented annual-loss scenarios, fetch or import threat intelligence, run a reproducible assessment, inspect asset and portfolio losses, compare a remediation scenario, export a report, and recover the project from a backup. All those core workflows remain usable without network access after installation. Demo data and synthetic events are visibly identified and isolated from assessment evidence.

Version 1 includes asset/software/CVE inventory; source freshness and provenance; user-entered risk assumptions; ALE, P50, P95 and exceedance curves; immutable assessment history; baseline/what-if comparison; a local dashboard; CSV/JSON and printable reports; local access protection; and backup/restore.

Automatic network scanning, endpoint agents, SIEM integrations, exploit detection, enterprise SSO, multi-tenancy, paid AI, and public production hosting are outside this version. In particular, the current project does not observe real incidents. Its Stripe, S3 and Salesforce names are fictional inventory entries, not paid integrations that CRQ needs to purchase.

## What the review established

The project contains a 491-line `main.py`, a 211-line `index.html`, 11 seeded assets, five distinct CVEs, and two SQLite tables. All three existing checks pass: one risk calculation, seeded event-plan repeatability, and the fixed-port launcher configuration. `pip check` reports no broken dependency requirements. These checks do not establish security, model validity, browser reliability, or production readiness.

The additional [diagnostic report](docs/baseline-verification.json) has 20 observations: five PASS entries, 11 ISSUE entries, four contextual observations, and no verification-harness failures. PASS entries are observations, not 20 passing product tests. The diagnostics use a temporary database and blocked/mocked network access. The original database SHA-256 was unchanged.

Reproduced issues and their repair phases:

1. **Duplicate CVEs inflate probability.** Repeating one CVE changes vulnerability from 0.20 to 0.36. Deduplicate inventory associations in phase 2 and test invariance in phase 4.
2. **Zero impact crashes.** An impact of zero raises `ZeroDivisionError` in PERT sampling. Handle constant/zero losses explicitly in phase 4.
3. **Negative impact creates negative financial loss.** Input validation and model-level guards belong in phases 2 and 4.
4. **CVSS v4-only data is read as zero.** Add version-aware parsing and preserve unsupported/missing status in phase 3.
5. **Failed refresh overwrites freshness.** Cached values survive, but their timestamp is made current. Store attempt time separately from successful source time in phase 3.
6. **Drift changes losses without changing their curves.** All 11 assets changed ALE while their curves stayed unchanged. Derive results from one sample set and isolate animation in phases 4 and 6.
7. **Synthetic events change real intelligence records.** The fixture changed stored EPSS from 0.20 to 0.271. Use a separate demo database and scenario overlay in phases 2 and 6.
8. **Portfolio P95 adds asset P95 values.** A deterministic counterexample gives individual P95s summing to zero while portfolio P95 is 100. Aggregate annual samples before computing percentiles in phase 4.
9. **A connection joining a broadcast can interrupt the loop.** Reproduced `RuntimeError: Set changed size during iteration`. Use a snapshot of clients and bounded per-client sends in phase 6.
10. **A dashboard push changes `last_poll` without fetching a feed.** Separate dashboard activity, assessment completion, and feed freshness in phases 3 and 6.
11. **An initial WebSocket send failure leaves the client registered.** Put the entire connection lifecycle inside cleanup logic in phase 6.

Additional observations: a first offline refresh completes, but missing intelligence becomes zero/false; assets without known CVEs receive an implicit 1% probability floor; `/health` says `ok: true` even when feeds are degraded; live feeds refresh only at startup; history is overwritten; dependencies have broad version bounds; the browser uses two external CDNs; and the project is not currently a Git repository. These are explicitly addressed below. The existing virtual environment uses Python 3.9.6, whose branch is end-of-life according to the [Python version status page](https://devguide.python.org/versions/).

See [verification scope and code locations](docs/VERIFICATION.md) for what was and was not tested.

## Target architecture

```mermaid
flowchart TD
    U[Local browser at 127.0.0.1:8002] --> A[FastAPI routes and input validation]
    A --> I[Inventory and scenario services]
    A --> R[Assessment and report services]
    A --> J[Bounded job coordinator]
    F[Optional EPSS / CISA feeds / NVD enrichment] --> C[Feed adapters: validate, cache, back off]
    O[Offline imports and dated fixtures] --> C
    J --> C
    C --> D[(Local SQLite: facts, versions, history)]
    I --> D
    J --> M[Pure NumPy annual-loss engine]
    D --> M
    M --> R
    R --> D
    D --> Q[Cached dashboard read model]
    Q --> A
    Q --> W[WebSocket notification and snapshot resync]
    W --> U
    D --> B[Local backup and report files]
    X[Explicit demo mode] --> Y[(Separate demo SQLite + synthetic overlay)]
```

Use one Uvicorn worker. Keep SQLite on a local disk, enable foreign keys, use short transactions, a busy timeout and WAL where appropriate, and serialize writes through the job/service layer. Do not hold a write transaction while waiting for a feed. SQLite permits one writer at a time; this design deliberately fits its [local-application use case](https://www.sqlite.org/whentouse.html).

Keep the current frontend approach: HTML, CSS, browser JavaScript and Chart.js. Split the file into maintainable modules; compile the existing Tailwind styling once or replace it with local CSS. Vendor a pinned Chart.js build with its license. Serve everything from the same FastAPI origin. A React rewrite, Redis, Celery, Kubernetes and a second frontend server would add work without solving the current problems.

Proposed layout, to be created incrementally:

```text
CRQ/
  run.py                       # fixed localhost:8002 launcher
  app/
    application.py             # app factory and lifespan
    config.py                  # absolute local paths and limits
    api/                       # inventory, assessments, reports, health, websocket
    schemas/                   # validated request/response contracts
    db/                        # models, sessions, repositories
    services/                  # inventory, assessments, comparisons, reports
    feeds/                     # epss, kev, optional nvd, cached/offline adapter
    risk/                      # input assumptions, distributions, simulation, aggregation
    jobs/                      # one coordinator, locks, recovery, progress
    demo/                      # explicit synthetic scenario generator
    security/                  # local session, origin/CSRF checks
    static/                    # HTML, local CSS/JS, vendored Chart.js
  migrations/                  # Alembic revisions
  data/                        # assessment DB, separate demo DB, feed cache (ignored)
  backups/                     # local rotating backups (ignored)
  tests/                       # unit, integration, fault, browser tests + fixtures
  docs/                        # methodology, operation, verification
  requirements.txt             # reviewed direct dependencies
  requirements-lock.txt        # resolved runtime versions
  requirements-dev.txt         # local verification tools
```

**Storage contracts.** Use `assets`, `asset_software` and unique `software_cves` associations; `intel_observations` for per-source facts and provenance; `feed_runs` for attempts/errors/cursors; `risk_scenarios` for explicit assumptions; `assessments` for immutable input snapshots and model/runtime/seed metadata; `assessment_results` for asset and portfolio outputs; and `jobs`, `events`, `audit_log`, `sessions` for operations. Versioned JSON is suitable for complete scenario/input snapshots; do not attempt to rebuild past runs from today's mutable inventory.

For intelligence, preserve value, source, source version/date, fetched-at, last-success-at, status and error separately. Missing EPSS/CVSS is `null`/unknown. KEV membership is unknown until a successful catalog lookup establishes true or false. An empty successful response and a failed request are different states. Retain raw-source hashes or bounded dated source files for traceability.

**API contracts.** Keep `/api/dashboard` and `/ws` compatible while introducing versioned inventory/import, scenario, assessment, job-status and export routes. Long work returns `202` and a job ID; the dashboard reads stored/cached results. A completed assessment appears atomically. Validation errors are structured `422` responses, conflicts are `409`, and readiness failures return `503` with a useful reason. GET requests never trigger assessments or feed refreshes.

**Jobs and updates.** One bounded local work queue handles refresh and assessment tasks. Run blocking work away from the ASGI event loop, with a separate DB session per task. Record queued/running/completed/failed/cancelled state. After a restart, mark interrupted work honestly and allow retry; do not silently treat it as completed. Send `run_id`, `sequence` and `assessment_id` with updates. On reconnect or a gap, reload an authoritative HTTP snapshot. Drop or coalesce superseded notifications for slow clients.

**Modes.** Keep two independent settings: `DATA_MODE=assessment|demo` and `NETWORK_MODE=offline|online`. Default to assessment/offline; assessment data has no random movement. Offline prevents all outbound requests and uses imported or cached evidence with visible dates. Demo uses a separate database and labels synthetic events; it can run offline too. Enabling online access never enables simulation. A missing source value must never silently become a fixture marked as real.


**Legacy data and coverage.** The old database has mixed source intelligence with simulation and has no reliable provenance for all current values. Preserve it, but mark migrated outputs and intelligence `legacy-unverified` until verified source import/refresh establishes new provenance. Do not infer that stored EPSS, KEV flags or old ALE values are observed facts. CVE associations need applicability evidence: affected, unaffected or unknown; a version string alone is not a proven match. An empty inventory or incomplete scenario set is not a zero-risk portfolio. Display assessment coverage and exclude incomplete runs from “complete” status.

**Health and recovery.** Liveness means the process can answer; readiness means the required local database/schema and job worker are usable; feed quality is a separate state. A useful cached/offline application may be ready while external sources are unavailable. Restarted/interrupted jobs must remain visibly interrupted until a new attempt completes. Resetting local credentials or restoring a backup invalidates sessions. Retention must preserve inputs and model versions required to reproduce every retained assessment.

**Security sequencing.** Private reads, writes, exports and WebSockets require local session protection before they are added. Bound import size, decompressed size, event counts, simulation work and queue depth before allocating expensive resources. Restrict outbound destinations and redirects to configured source adapters. These requirements are part of the local scope and use no paid security service.

## Risk methodology to implement

Treat the result as an assumption-based estimate, not a calibrated prediction or a FAIR certification. FIRST defines EPSS as a probability of exploitation activity in the next 30 days, and explicitly says it does not represent the context or impact of a particular organization. Therefore the current direct use of EPSS as an organization's annual conditional loss probability is not justified. [FIRST EPSS FAQ](https://www.first.org/epss/faq)

For each documented threat scenario, collect a threat-event rate per year, a conditional probability of loss, and primary/secondary impact assumptions. Store units, rationale, evidence, owner and review date. Use EPSS, KEV and CVSS as separately displayed prioritization evidence; any mapping from them into scenario assumptions must be visible, versioned and described as a heuristic. No automatic “30-day EPSS × 12” conversion.

The initial model uses `lambda = annual_threat_event_rate × probability_of_loss_given_event`. For each simulated year, draw `N ~ Poisson(lambda)` and sum independently drawn event losses `L1 + ... + LN`. Each event can include a primary loss and a secondary loss that occurs with an explicit conditional probability. Document the independent-event assumption; shared business incidents must not be counted multiple times across assets. A shared-event sensitivity scenario can expose concentration risk without claiming that its dependence is calibrated.

Use PERT only when `low < high` and `0 <= low <= likely <= high`; return a constant when all three equal, including zero. Reject negatives, infinities, NaN and invalid probabilities. Model complete zero-loss cases correctly. Deduplicate CVEs before prioritization, and make residual non-CVE risk an explicit scenario instead of a hidden 1% floor.

Compute asset summaries and curves from the same annual sample arrays. Compute portfolio loss by summing the applicable scenario losses within each simulated year, then calculate portfolio mean/P50/P95/curve. Adding means is valid; adding marginal P95s is not generally valid. State the dependence assumption on the report. P95 is a simulated annual-loss percentile, not a confidence interval or a guarantee of maximum loss.

Store model version, explicit seed, sample count, input hash, pinned runtime/library versions, currency and time horizon. Keep calculations at full precision until presentation. Reproduction guarantees apply within the pinned environment and documented tolerances. Start at 10,000 annual samples, examine 100,000-sample convergence on reference cases, and report Monte Carlo uncertainty; do not promise identical risk rankings for statistically indistinguishable scenarios. Keep USD as the original model currency; project operating cost in INR is a separate concept. Do not relabel dollars as rupees without a recorded conversion.

## How to execute this plan

This is the authoritative checklist: **90 implementation tasks and 27 acceptance gates across nine phases**. The visual review is generated from these tasks. All implementation checkboxes start unchecked; the planning review itself does not complete implementation work.

1. Start with P1-T01 and follow the tasks in printed order. Finish a phase’s three gates before starting the next phase. Some evidence can be collected while building; no phase skips its exit review.
2. **Builder** means you or the coding assistant implementing the task. **You** means the project owner providing business assumptions or checking usability. **You + builder** requires both implementation and an explicit review of the relevant inputs/results; fictional defaults can support development while real assumptions remain pending.
3. For each task, read its work, expected deliverable and check. Implement the smallest complete change, run the relevant check and save the result. A checkbox is marked complete only with evidence, never because code was merely written.
4. Record evidence under `docs/implementation-evidence/Pn/` with task/gate ID, source revision, date, command or manual steps, expected versus actual result and any unresolved defect. These are proposed directories, not claims that evidence already exists.
5. If a check fails, keep the task open, repair it and rerun the affected checks. Move unrelated feature ideas to a later backlog. Do not bypass correctness, access or recovery gates to save time.
6. The HTML checkboxes are a read-only reflection of this Markdown file. Mark tasks here only after verification, then regenerate the visual review. No browser checkbox can certify a passing test.

A useful implementation instruction is: “Complete P2-T04, preserve the existing database, run its migration checks and record the evidence.” Use the IDs to keep work concrete. The default is one builder working sequentially; no paid collaboration service is required.

## Completion phases and acceptance gates

Each phase has **₹0 required software/API/hosting spend** on existing hardware. Hours are estimates, not deadlines. Tasks include implementation and their immediate checks; phase gates are the final acceptance evidence. All tasks and gates below are pending.

### Phase 1 — Preserve the baseline and define the finish line · 8–12 hours

**Outcome:** Scope, baseline backup, environment inventory and traceable issue register.

**Depends on:** Existing code and database; no previous phase required.

**Deliverables:** `docs/scope.md; docs/baseline.md; local backup; test fixtures; local Git history.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P1-T01 · Freeze the version-1 scope** — **Owner:** You + builder.
  - **Work:** Record one local operator, supported computer/OS, localhost:8002, offline core workflows, USD risk outputs and the ₹0 service budget.
  - **Done when:** Scope includes inventory, assessments, comparisons, reports and recovery; excluded integrations are listed.

- [ ] **P1-T02 · Make a consistent baseline backup** — **Owner:** Builder.
  - **Work:** Back up SQLite using its backup API or a stopped database; copy source and record hashes before refactoring.
  - **Done when:** Backup opens separately, passes integrity checks and contains 11 assets and five CVE records.

- [ ] **P1-T03 · Create local version control** — **Owner:** Builder.
  - **Work:** Initialize local Git and ignore databases, WAL/SHM files, secrets, backups, private imports, exports and environments; commit a clean baseline.
  - **Done when:** Status contains source/documentation only; a baseline revision can be restored without exposing private files.

- [ ] **P1-T04 · Record the environment** — **Owner:** Builder.
  - **Work:** Record Python, packages, OS/CPU architecture, startup command, file locations and existing dependency bounds.
  - **Done when:** Another developer can identify the exact legacy environment; Python 3.9 is labeled legacy, not the target runtime.

- [ ] **P1-T05 · Capture the current test baseline** — **Owner:** Builder.
  - **Work:** Run both existing test scripts, pip check and the isolated diagnostic probes; preserve their results and source hashes.
  - **Done when:** All three existing checks pass and the 11 known issue observations remain explicitly open.

- [ ] **P1-T06 · Prepare representative fixtures** — **Owner:** Builder.
  - **Work:** Create fictional normal, empty, malformed, duplicate-CVE, zero-impact and 100-asset datasets with known expected properties.
  - **Done when:** Fixtures have provenance, expected outcomes and no private organization data; tests need no external services.

- [ ] **P1-T07 · Create the requirements and defect register** — **Owner:** Builder.
  - **Work:** Assign requirements and the R01–R11 findings to task IDs and acceptance gates; distinguish product defects from missing verification.
  - **Done when:** Every in-scope workflow and known finding has an implementation owner and verification destination.

- [ ] **P1-T08 · Record the business inputs** — **Owner:** You.
  - **Work:** Choose which asset inventory is real, its owners, impact units, acceptable loss assumptions and evidence sources; use labeled fictional values until real inputs exist.
  - **Done when:** No invented amount or probability is presented as your organization’s observed risk; missing inputs remain incomplete.

- [ ] **P1-T09 · Define the daily work routine** — **Owner:** You + builder.
  - **Work:** Use one task at a time: implement, run its check, save evidence, review the change and update the checklist. Document how to run current tests.
  - **Done when:** Each completed task records revision, command or manual steps, result and evidence location.

- [ ] **P1-T10 · Rehearse restoration and close the baseline** — **Owner:** Builder.
  - **Work:** Restore the source/database backup to a separate temporary directory and compare counts and hashes.
  - **Done when:** Restore instructions work; original files are intact; phase-1 evidence is saved before structural changes.

**Acceptance gates — pending:**

- [ ] **P1-G01** — Backup restores independently with correct inventory and SQLite integrity; original database/source remain intact.
- [ ] **P1-G02** — The three original checks and diagnostic harness run with no production writes; all 11 known issues are tracked.
- [ ] **P1-G03** — Scope, input ownership, zero-spend boundary and requirement-to-task coverage are recorded; all ten tasks have evidence.

**Errors reduced:** Data loss, scope growth, unsupported claims and changes without a rollback.

**If verification fails:** Restore the baseline copy; never overwrite the only database backup.

### Phase 2 — Runtime, module boundaries and data contracts · 20–30 hours

**Outcome:** A supported, testable local application foundation without changing risk claims.

**Depends on:** P1-G01, P1-G02, P1-G03.

**Deliverables:** `app/application.py; app/config.py; app/db/; app/schemas/; app/jobs/; app/security/; migrations/; dependency locks.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P2-T01 · Create and lock the supported environment** — **Owner:** Builder.
  - **Work:** Build a separate environment targeting supported Python 3.13; resolve compatible runtime/dev dependencies and preserve the old environment for rollback.
  - **Done when:** Clean installation from the lock and pip check succeed on the declared OS/architecture; licenses are inventoried.

- [ ] **P2-T02 · Extract an app factory and module boundaries** — **Owner:** Builder.
  - **Work:** Split startup, models, adapters, risk functions, services and routes; keep a main:app compatibility shim until callers migrate.
  - **Done when:** Imports cause no network calls or background jobs; existing route shapes remain tested during the refactor.

- [ ] **P2-T03 · Define explicit configuration** — **Owner:** Builder.
  - **Work:** Use absolute data paths, fixed 127.0.0.1:8002, one worker, validated limits, DATA_MODE=assessment|demo and NETWORK_MODE=offline|online. Default to assessment/offline.
  - **Done when:** Invalid settings fail clearly; working directory cannot change the database; offline and demo can be combined independently.

- [ ] **P2-T04 · Create migrations and classify legacy records** — **Owner:** Builder.
  - **Work:** Create versioned tables and migrate a COPY of the old database. Mark old results/intelligence legacy-unverified because synthetic events may have modified them.
  - **Done when:** Empty and legacy migrations pass; old data is preserved without being relabeled as verified evidence; refresh/import is needed to establish trusted provenance.

- [ ] **P2-T05 · Validate inventory and scenario contracts** — **Owner:** Builder.
  - **Work:** Add unique IDs/CVE associations, finite nonnegative amounts, strict booleans/enums, probability bounds, currency/time units and CVE applicability status with evidence.
  - **Done when:** Duplicate identifiers, malformed CVEs, NaN/inf and invalid values are rejected; unknown applicability differs from confirmed affected/unaffected.

- [ ] **P2-T06 · Implement repository and transaction rules** — **Owner:** Builder.
  - **Work:** Use one session per task, foreign keys, short transactions, serialized writes, a busy timeout and deliberate WAL configuration. Add version fields for conflict detection.
  - **Done when:** Concurrent edits cannot silently overwrite each other; rollback leaves no partial data; network calls occur outside database transactions.

- [ ] **P2-T07 · Isolate assessment data from demo data** — **Owner:** Builder.
  - **Work:** Create separate configured databases and explicit fixture-loading commands; never auto-seed fictional records into a real empty assessment database.
  - **Done when:** Demo events cannot write assessment evidence; first-run assessment UI reports no assessment rather than a fabricated zero-risk result.

- [ ] **P2-T08 · Establish access protection before mutation APIs** — **Owner:** Builder.
  - **Work:** Add single-operator local bootstrap/login, vetted password hashing, server-side sessions, host/origin checks and CSRF protection. Protect private reads, writes and WebSockets.
  - **Done when:** Unauthenticated private access and cross-origin mutations are rejected; bootstrap cannot be claimed from another origin; minimal liveness reveals no private data.

- [ ] **P2-T09 · Create the bounded job coordinator** — **Owner:** Builder.
  - **Work:** Implement persisted job states, one local execution owner, queue limits, progress/heartbeat and cooperative cancellation between bounded chunks. Detect duplicate startup.
  - **Done when:** One request executes once; full queues reject predictably; stopping a job cannot falsely mark still-running thread work as cancelled or commit partial results.

- [ ] **P2-T10 · Verify compatibility and migration rollback** — **Owner:** Builder.
  - **Work:** Run current checks plus new configuration, session, transaction and migration tests; document changes needed to the launcher’s old reload=True assertion.
  - **Done when:** Port remains 8002; development reload is tested separately; restore returns to the legacy database without in-place destructive downgrade.

**Acceptance gates — pending:**

- [ ] **P2-G01** — Clean supported environment installs; importing modules has no side effects; actual port conflict fails without choosing another port.
- [ ] **P2-G02** — Empty and legacy migrations, constraints, absolute paths and rollback pass on copies; demo/assessment separation holds.
- [ ] **P2-G03** — Private routes are protected before feature work; only one job owner runs; cancellation and full queues preserve consistency.

**Errors reduced:** Dependency drift, contaminated migration, duplicate records, accidental exposure and competing workers.

**If verification fails:** Restore the previous environment/source plus its compatible database backup; do not run old code against a newer schema.

### Phase 3 — Reliable public feeds and offline imports · 20–32 hours

**Outcome:** Source facts with provenance, bounded requests and a working offline path.

**Depends on:** P2-G01, P2-G02, P2-G03.

**Deliverables:** `app/feeds/; source schemas; feed_runs/intel_observations; dated fixtures; adapter tests.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P3-T01 · Define a common adapter contract** — **Owner:** Builder.
  - **Work:** Return normalized records plus source/version/date, coverage and error state; allow only configured official feed destinations.
  - **Done when:** Empty valid responses, incomplete responses and failed requests are distinguishable; unknown values do not become zero or false.

- [ ] **P3-T02 · Separate evidence time from application activity** — **Owner:** Builder.
  - **Work:** Store source publication date, fetched-at, last attempt and last successful validation independently from assessment completion and dashboard push time.
  - **Done when:** Failures and WebSocket activity cannot refresh evidence age; displayed timestamps have UTC storage and explicit local presentation.

- [ ] **P3-T03 · Implement EPSS enrichment** — **Owner:** Builder.
  - **Work:** Batch only relevant CVEs for the small inventory; respect documented lookup use and use dated daily-file import for bulk data. Validate scores and dates.
  - **Done when:** Known, missing, duplicate and out-of-range scores have fixture tests; EPSS remains 30-day evidence and is never silently annualized.

- [ ] **P3-T04 · Implement version-aware CVSS with optional NVD** — **Owner:** Builder.
  - **Work:** Parse supported v4/v3.1/v3.0/v2 metrics while preserving source/version and real zero values. Keep NVD network enrichment disabled until current terms and rate limits are verified.
  - **Done when:** The v4-only 9.3 fixture returns 9.3; unsupported or missing metrics return unknown; disabling NVD does not block assessments.

- [ ] **P3-T05 · Implement KEV catalog enrichment** — **Owner:** Builder.
  - **Work:** Validate complete catalogs and source metadata; support the official CISA mirror with recorded provenance. Distinguish catalog absence from unavailable evidence.
  - **Done when:** Only a complete successful catalog establishes nonmembership; partial/malformed catalogs cannot erase prior verified entries.

- [ ] **P3-T06 · Persist a bounded last-good cache** — **Owner:** Builder.
  - **Work:** Fetch before opening write transactions; validate then commit source observations atomically. Retain source hashes and enough dated inputs for reproducibility.
  - **Done when:** Partial failures retain last-good facts and their dates; unchanged content avoids duplicate histories; cache pruning does not break saved assessments.

- [ ] **P3-T07 · Add refresh scheduling and request controls** — **Owner:** Builder.
  - **Work:** Refresh only when due; coalesce manual requests; use source-specific pacing, Retry-After, bounded retries/jitter/timeouts and response-size limits. Keep startup independent of network success.
  - **Done when:** Repeated clicks do not cause request bursts; offline mode produces no outbound requests; slow feeds do not freeze dashboard reads.

- [ ] **P3-T08 · Support offline evidence import** — **Owner:** Builder.
  - **Work:** Accept dated CSV/JSON and supported compressed feed files with preview, schema checks, provenance and decompressed-size/row limits.
  - **Done when:** Invalid or oversized files roll back; importing a fixture cannot mark it as live observed evidence; cold offline startup is usable.

- [ ] **P3-T09 · Test adapter failure and date handling** — **Owner:** Builder.
  - **Work:** Exercise timeout, 429/500, invalid JSON, partial results, future/invalid dates, invalid numeric values and changing schemas with mocked responses.
  - **Done when:** All failure cases preserve consistent records, show actionable source status and leave the app usable.

- [ ] **P3-T10 · Record source terms and attribution** — **Owner:** Builder.
  - **Work:** Save official source URLs, checked dates, licenses/attribution, enabled adapter settings and the optional-NVD decision. Define behavior if a feed disappears.
  - **Done when:** The default path requires no billing account or paid key; unavailable sources use labeled cache/imports, never a paid fallback.

**Acceptance gates — pending:**

- [ ] **P3-G01** — Each enabled adapter passes normal/partial/malformed/versioned fixtures, including the CVSS v4-only regression.
- [ ] **P3-G02** — Failed refresh preserves facts and source freshness; offline mode makes zero external requests; missing evidence stays unknown.
- [ ] **P3-G03** — Pacing, coalescing, size limits and attributed source provenance are verified; optional NVD stays disabled if its prerequisite is unresolved.

**Errors reduced:** False freshness, silent zeros, throttling bursts, malformed-source corruption and reliance on paid fallbacks.

**If verification fails:** Keep last-good source snapshots; disable a failed adapter without deleting assessment history.

### Phase 4 — Correct, explainable annual-loss engine · 32–50 hours

**Outcome:** A documented scenario model with verifiable mathematics and coherent portfolio results.

**Depends on:** P3-G01, P3-G02, P3-G03; optional NVD may remain disabled.

**Deliverables:** `app/risk/; methodology worksheet; reference samples; analytic/property tests; versioned assessment inputs.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P4-T01 · Specify the model and scenario boundaries** — **Owner:** You + builder.
  - **Work:** Define annual threat-event rate, conditional loss probability, primary/secondary loss units, affected assets and mutually exclusive/shared incident boundaries.
  - **Done when:** Every parameter has meaning, rationale and provenance; EPSS/CVSS/KEV are evidence, not automatic calibrated annual probabilities.

- [ ] **P4-T02 · Validate all model inputs and resource limits** — **Owner:** Builder.
  - **Work:** Validate finite ranges, units, probability bounds, PERT ordering, scenario counts, event rates, sample count and memory/work budgets.
  - **Done when:** Invalid and unreasonably costly requests fail before allocation; the model does not silently cap losses to meet resource limits.

- [ ] **P4-T03 · Implement constant and PERT loss distributions** — **Owner:** Builder.
  - **Work:** Handle zero and constant losses explicitly; use PERT only for a nonzero range with a valid most-likely value.
  - **Done when:** Zero-impact inputs return zero instead of dividing by zero; invalid distributions fail with a useful validation error.

- [ ] **P4-T04 · Simulate independent event losses per year** — **Owner:** Builder.
  - **Work:** Draw Poisson event counts and sum separate primary/conditional-secondary losses for each event using bounded chunks.
  - **Done when:** Zero event rate gives zero loss; variable severity is not multiplied by event count as one reused draw; cancellation occurs safely between chunks.

- [ ] **P4-T05 · Make random streams reproducible** — **Owner:** Builder.
  - **Work:** Use explicit seeds, canonical stable scenario IDs, independent streams and an input hash covering all assumptions, evidence versions and model settings.
  - **Done when:** The same pinned environment and canonical inputs reproduce results; input/CVE ordering and duplicates cannot accidentally change the model.

- [ ] **P4-T06 · Aggregate asset and portfolio samples correctly** — **Owner:** Builder.
  - **Work:** Use the same yearly loss arrays for means, percentiles and curves. Shared scenarios own unique loss components; allocate those once across assets before summing the portfolio.
  - **Done when:** Portfolio P95 is computed from joint samples; loss allocation reconciles to portfolio totals; drift cannot change summaries without changing the distribution.

- [ ] **P4-T07 · Implement sensitivity and fair comparisons** — **Owner:** Builder.
  - **Work:** Run explicit low/base/high assumptions and baseline/what-if scenarios with stable random streams where appropriate; disclose dependence and Monte Carlo variability.
  - **Done when:** A sensitivity run cannot mutate its parent; unchanged assumptions produce consistent comparisons; small differences are not presented as certain improvements.

- [ ] **P4-T08 · Store reproducible model artifacts** — **Owner:** Builder.
  - **Work:** Persist immutable scenario/evidence snapshots, model/runtime versions, seeds, units, sample count and numerical outputs; bound optional sample-file retention.
  - **Done when:** A completed run can be reconstructed without reading today’s inventory or fetching today’s feeds; partial/cancelled runs are not published.

- [ ] **P4-T09 · Validate numerical properties and reference cases** — **Owner:** Builder.
  - **Work:** Test duplicate invariance, repeatability, nonnegative finite losses, monotone curves, valid probabilities, portfolio counterexample and Poisson compound-loss mean/variance.
  - **Done when:** Reference cases pass predeclared statistical tolerances; no false assertion requires mean < P95 or positive P50 for rare events.

- [ ] **P4-T10 · Review convergence and explainability** — **Owner:** You + builder.
  - **Work:** Compare 10,000 and 100,000 samples on fixed reference scenarios and multiple seeds; distinguish loss uncertainty from simulation error and unsupported business assumptions.
  - **Done when:** A methodology worksheet explains every output; convergence limits are recorded; illustrative assumptions remain clearly labeled.

**Acceptance gates — pending:**

- [ ] **P4-G01** — Zero/constant/invalid/extreme inputs, bounded work and per-event primary/secondary loss behavior pass deterministic checks.
- [ ] **P4-G02** — Analytic mean/variance, duplicate invariance, reproducibility, coherent curves, shared-loss reconciliation and the P95 counterexample pass.
- [ ] **P4-G03** — Convergence and sensitivity evidence is saved; full inputs are reproducible; no unsupported calibrated accuracy or loss guarantee is claimed.

**Errors reduced:** Invalid distributions, duplicate evidence inflation, wrong annualization, double-counted incidents and incorrect tail risk.

**If verification fails:** Retain the previous versioned model and immutable runs; never rewrite an old result under a new model version.

### Phase 5 — Complete inventory and assessment workflows · 20–30 hours

**Outcome:** A usable sequence from inventory to immutable assessments and remediation comparisons.

**Depends on:** P4-G01, P4-G02, P4-G03.

**Deliverables:** `app/api/; app/services/; import contracts; assessment history; API integration tests.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P5-T01 · Publish the API and error contracts** — **Owner:** Builder.
  - **Work:** Define versioned inventory/import/scenario/assessment/job/export routes, typed responses, pagination and stable error codes; keep the old dashboard contract during transition.
  - **Done when:** Long work returns a job ID; validation/conflict/readiness errors are distinct; GET routes never start mutations.

- [ ] **P5-T02 · Implement inventory editing and archival** — **Owner:** Builder.
  - **Work:** Create, update and archive assets/software/CVE associations with applicability evidence, version checks and referential constraints.
  - **Done when:** A stale edit returns conflict; archival preserves old runs; confirmed-unaffected and unknown CVEs are not treated identically.

- [ ] **P5-T03 · Build atomic CSV/JSON import** — **Owner:** Builder.
  - **Work:** Provide a downloadable sample/template, bounded parsing, explicit field mapping, row-level errors and a preview tied to the submitted file hash.
  - **Done when:** Committing imports exactly the reviewed content; duplicate IDs are handled by an explicit policy; invalid imports leave no partial writes.

- [ ] **P5-T04 · Implement complete scenario editing** — **Owner:** You + builder.
  - **Work:** Collect rate/probability and loss ranges with units, rationale, ownership, evidence and review date; distinguish missing values from explicit zero.
  - **Done when:** Incomplete scenarios cannot produce a seemingly complete portfolio assessment; fictional defaults are visible and editable.

- [ ] **P5-T05 · Freeze assessment inputs at submission** — **Owner:** Builder.
  - **Work:** Atomically snapshot selected inventory, scenario and evidence versions when the run is requested, before it waits in the queue.
  - **Done when:** Editing an asset or refreshing a feed while queued cannot alter that run’s inputs; the UI shows exactly what was assessed.

- [ ] **P5-T06 · Handle duplicate, failed and interrupted jobs** — **Owner:** Builder.
  - **Work:** Persist idempotency keys plus request hashes; coalesce identical submissions, reject key reuse with different content, and retry failures as new linked attempts.
  - **Done when:** Double clicks create one operation; interrupted jobs never look completed; retry/cancel preserves history and leaves no half-published assessment.

- [ ] **P5-T07 · Add immutable history and freshness checks** — **Owner:** Builder.
  - **Work:** List and retrieve saved runs, input versions and comparison metadata; detect when current inventory/assumptions have changed since a run.
  - **Done when:** Restart preserves all completed runs; the user can select an older run without it being overwritten by a current-data refresh.

- [ ] **P5-T08 · Implement remediation what-if workflows** — **Owner:** You + builder.
  - **Work:** Copy the baseline scenario, record the proposed control and justified parameter changes, then compute a linked comparison. Keep optional remediation cost inputs separate.
  - **Done when:** Parent inputs are unchanged; both scenarios use the same currency and horizon; no improvement or financial return is fabricated.

- [ ] **P5-T09 · Record domain events and activity history** — **Owner:** Builder.
  - **Work:** Record imports, edits, run lifecycle and exports with local timestamps and actor/session identity, excluding sensitive credentials.
  - **Done when:** Every displayed event has a stable ID and source; synthetic events cannot enter observed activity history.

- [ ] **P5-T10 · Exercise the whole API workflow** — **Owner:** Builder.
  - **Work:** Run import → edit → assess → revise → reassess → compare → restart with valid, malformed, concurrent and duplicate requests.
  - **Done when:** Results reconcile to saved inputs; failed transactions roll back; session protection remains active for every new route.

**Acceptance gates — pending:**

- [ ] **P5-G01** — Import preview/commit, CRUD, conflicts, applicability and invalid-row rollback pass with protected routes.
- [ ] **P5-G02** — Queued-run snapshots, idempotency, cancellation/retry and immutable history survive edits, feed refreshes and restarts.
- [ ] **P5-G03** — Baseline/what-if comparison is reproducible and cannot mutate its parent; incomplete coverage is visible and never reported as complete zero risk.

**Errors reduced:** Partial imports, repeated runs, changing inputs mid-calculation, lost history and misleading comparisons.

**If verification fails:** Rollback the affected transaction; retain failed job evidence and the previous complete assessment.

### Phase 6 — Honest dashboard and reliable updates · 20–32 hours

**Outcome:** An accessible local interface whose numbers agree with saved assessments.

**Depends on:** P5-G01, P5-G02, P5-G03.

**Deliverables:** `app/static/; WebSocket lifecycle; local Chart.js/CSS assets; browser interaction tests.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P6-T01 · Package the frontend locally** — **Owner:** Builder.
  - **Work:** Split the existing HTML/CSS/JS into maintainable files, vendor pinned Chart.js with its license and compile/remove runtime Tailwind CDN loading.
  - **Done when:** All styles, charts, fonts/icons if used and UI modules load with external network requests blocked.

- [ ] **P6-T02 · Design honest state and freshness displays** — **Owner:** Builder.
  - **Work:** Show assessment/demo mode, network mode, source dates, data completeness, selected run and changes since assessment. Use distinct loading, empty, stale and error states.
  - **Done when:** No assessment is not displayed as $0 risk; dashboard activity cannot imply freshly fetched evidence or a newly completed run.

- [ ] **P6-T03 · Build inventory/import/scenario screens** — **Owner:** Builder.
  - **Work:** Add forms, import preview, row errors, applicability and assumption editing with accessible labels, keyboard navigation and safe text rendering.
  - **Done when:** The user can complete edits without modifying JSON manually; validation errors point to the exact field/row and preserve entered work.

- [ ] **P6-T04 · Add asset and portfolio result views** — **Owner:** Builder.
  - **Work:** Display annual ALE/P50/P95, labeled exceedance curves, source evidence, units, sample count, methodology and uncertainty for the selected saved run.
  - **Done when:** Numbers reconcile to the stored assessment; axes and probability units are explicit; report and dashboard use the same result version.

- [ ] **P6-T05 · Add history and remediation comparison views** — **Owner:** Builder.
  - **Work:** Support selecting saved runs, side-by-side assumption changes and outcome differences with clear stale-input and low-confidence notices.
  - **Done when:** A live refresh cannot silently replace a manually selected historical run; baseline and what-if identities remain visible.

- [ ] **P6-T06 · Repair the entire WebSocket lifecycle** — **Owner:** Builder.
  - **Work:** Authorize and check origin before accept; place registration/initial send/receive inside finally cleanup; iterate a client snapshot and bound per-client sends/queues.
  - **Done when:** A joining, failing or slow client cannot crash broadcasts or stall other clients; failed initial sends leave no registered client.

- [ ] **P6-T07 · Implement reconnect and authoritative resync** — **Owner:** Builder.
  - **Work:** Send process-run ID, sequence and assessment ID; detect gaps/restarts/out-of-order messages; back off reconnects and resync through the HTTP snapshot.
  - **Done when:** Clients recover after disconnect/restart; initial fetch and malformed messages have handled errors; duplicate events are not rendered twice.

- [ ] **P6-T08 · Bound browser work and remove stale rows** — **Owner:** Builder.
  - **Work:** Limit chart/event history, dispose obsolete listeners/timers/charts, remove archived rows and coalesce high-frequency notifications.
  - **Done when:** Repeated navigation and a 30-minute session keep browser state bounded; archived assets vanish from current inventory but remain in old runs.

- [ ] **P6-T09 · Finish explicit demo behavior** — **Owner:** Builder.
  - **Work:** Run synthetic animation/events only against the separate demo database; label them and provide a clear route back to assessment mode.
  - **Done when:** Demo events never look like observed incidents or change assessment evidence; empty/custom demo inventories cannot crash fixed asset templates.

- [ ] **P6-T10 · Verify the interface in real browsers** — **Owner:** You + builder.
  - **Work:** Exercise desktop/narrow layouts, keyboard use, reduced motion, offline assets, fetch failure, connection churn, slow clients and archived assets.
  - **Done when:** Save actual browser evidence for each path; model tests or DOM mocks alone do not satisfy this task.

**Acceptance gates — pending:**

- [ ] **P6-G01** — Inventory → assessment → results → history → comparison works in-browser with coherent values, source dates and accessible labels.
- [ ] **P6-G02** — Join-during-broadcast, initial-send failure, slow clients, sequence gaps and restarts recover with no leaked clients or stale authoritative state.
- [ ] **P6-G03** — Offline styling/charts, bounded browser memory, archived-row removal and visibly isolated demo mode pass browser tests.

**Errors reduced:** Frozen updates, stale rows, socket leaks, misleading real-time labels and network-dependent styling.

**If verification fails:** Serve the last working frontend with compatible API responses; fall back to HTTP snapshots if live notifications fail.

### Phase 7 — Local protection, reports and audit trail · 16–24 hours

**Outcome:** Verified local access controls and reports that are safe and traceable.

**Depends on:** P6-G01, P6-G02, P6-G03; access controls already exist from phase 2.

**Deliverables:** `app/security/; export/report services; audit policy; local recovery procedure; adversarial tests.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P7-T01 · Finish local account recovery** — **Owner:** Builder.
  - **Work:** Document local-owner password reset/recovery through an explicit local command; rotate secrets and revoke sessions without emailing a paid service.
  - **Done when:** A remote web origin cannot reset the owner; recovery preserves business data and invalidates all prior sessions.

- [ ] **P7-T02 · Harden and test session behavior** — **Owner:** Builder.
  - **Work:** Use vetted salted password hashing, random session identifiers, expiry/rotation, login throttling and HttpOnly/SameSite cookies; document loopback-HTTP versus future HTTPS settings.
  - **Done when:** Credentials are never logged or placed in URLs; login/logout/expiry behave correctly and revoked sessions cannot read private results.

- [ ] **P7-T03 · Challenge every route and WebSocket boundary** — **Owner:** Builder.
  - **Work:** Test host/origin validation, CSRF checks, session enforcement and deny-by-default behavior across reads, writes, exports and sockets.
  - **Done when:** Malicious cross-origin requests and unauthenticated private access fail; the application remains bound to loopback without wildcard CORS.

- [ ] **P7-T04 · Bound untrusted inputs and file operations** — **Owner:** Builder.
  - **Work:** Test upload/decompression/row limits, path traversal, filenames, formula-like CSV, markup, Unicode and oversized WebSocket/HTTP messages; restrict outbound endpoints/redirects.
  - **Done when:** Bad inputs fail before expensive work; exported text cannot execute as spreadsheet formulas; imports cannot write arbitrary paths or fetch arbitrary URLs.

- [ ] **P7-T05 · Generate structured CSV and JSON exports** — **Owner:** Builder.
  - **Work:** Export selected saved assessments with schemas, currency/horizon, source versions, model/seed metadata, completeness and assumptions.
  - **Done when:** Exported totals and identifiers match the chosen run, preserve explicit unknowns and exclude credentials/local secret paths.

- [ ] **P7-T06 · Generate a readable printable report** — **Owner:** Builder.
  - **Work:** Create local HTML with executive summary, asset/portfolio results, assumption changes, uncertainty, dates, source attribution and known limitations; support browser Save as PDF.
  - **Done when:** A reviewer can trace every material number to the run; page breaks and charts print without needing a paid PDF service.

- [ ] **P7-T07 · Keep useful bounded audit history** — **Owner:** Builder.
  - **Work:** Record who changed inputs or exported reports and when; redact private tokens, bound retention and document that a local owner can modify local logs.
  - **Done when:** Audit entries join to operation IDs without leaking secrets; the UI does not claim tamper-proof audit guarantees.

- [ ] **P7-T08 · Verify export and error privacy** — **Owner:** Builder.
  - **Work:** Inspect exported reports, request logs and exception responses using representative private-looking fixtures and failures.
  - **Done when:** Only intended business fields appear; secrets, passwords, stack traces and unrelated machine paths are absent.

- [ ] **P7-T09 · Review dependency and source licenses** — **Owner:** Builder.
  - **Work:** Check the locked dependency inventory and advisories with free local tooling when online; include third-party notices and source attribution in the package.
  - **Done when:** Unresolved high-impact dependency issues are assessed before release; no trial-only or paid runtime component was introduced.

- [ ] **P7-T10 · Run the protection/report regression suite** — **Owner:** Builder.
  - **Work:** Test auth, reset, origin/CSRF, injection, limits and exports together using protected real application routes.
  - **Done when:** All protections still work after report generation and reconnects; negative cases and output reconciliation are recorded.

**Acceptance gates — pending:**

- [ ] **P7-G01** — Private HTTP/WebSocket access, sessions, logout/expiry/reset and cross-origin rejection pass; public liveness exposes no sensitive data.
- [ ] **P7-G02** — Input/file/resource restrictions and safe exports defeat the listed negative cases without bypassing protection or leaking secrets.
- [ ] **P7-G03** — CSV/JSON/print output reconciles to saved runs, includes assumptions/limitations/attribution, and needs no paid export service.

**Errors reduced:** Unwanted local access, unsafe imports/exports, leaked secrets and untraceable reporting.

**If verification fails:** Disable a faulty export route or restore the previous security configuration; never restore revoked sessions as active.

### Phase 8 — Offline operation, recovery and packaging · 16–24 hours

**Outcome:** A package that can start, fail honestly, recover and remain within local resource limits.

**Depends on:** P7-G01, P7-G02, P7-G03.

**Deliverables:** `README/runbook; install bundle; backup/restore commands; health/readiness; retention policies; recovery tests.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P8-T01 · Write the install and launch guide** — **Owner:** Builder.
  - **Work:** Document supported OS/architecture, Python version, locked install, first local login, data directories and the fixed startup command/port.
  - **Done when:** A clean directory can be installed and started from the guide; development reload and normal one-worker operation are distinct.

- [ ] **P8-T02 · Prepare offline runtime and installation assets** — **Owner:** Builder.
  - **Work:** Bundle frontend assets and dated fixtures; cache platform-specific wheels if an offline installation bundle is promised, with hashes/licenses.
  - **Done when:** Runtime works without internet after installation; a fully offline install is claimed only for the exact tested platform bundle.

- [ ] **P8-T03 · Implement consistent rotating backups** — **Owner:** Builder.
  - **Work:** Use SQLite backup/checkpoint-safe procedures and include source/model/input artifacts needed to reproduce retained runs; protect and rotate local backup files.
  - **Done when:** Backups are internally consistent, bounded in size and stored on an explicit existing destination; same-disk disaster limitations are documented.

- [ ] **P8-T04 · Implement validated restore** — **Owner:** Builder.
  - **Work:** Restore into a separate location, verify integrity/schema/version/artifact hashes, then deliberately select the restored data. Invalidate restored sessions and refresh local secrets as needed.
  - **Done when:** A corrupted/incompatible backup is rejected without damaging the current database; restored reports and reference runs match.

- [ ] **P8-T05 · Recover interrupted jobs and shut down cleanly** — **Owner:** Builder.
  - **Work:** Stop accepting work on shutdown, cooperatively finish/cancel within bounds, persist interrupted status and release the instance lock.
  - **Done when:** Restart after termination does not duplicate jobs, publish partial results or reuse a stale execution owner.

- [ ] **P8-T06 · Separate liveness, readiness and source health** — **Owner:** Builder.
  - **Work:** Keep liveness minimal; readiness checks usable DB/schema and worker heartbeat. Report feed quality separately and let useful cached/offline operation remain ready.
  - **Done when:** Dead workers or unusable DBs produce failed readiness; a feed outage alone does not falsely disable valid offline use.

- [ ] **P8-T07 · Set retention and local storage budgets** — **Owner:** You + builder.
  - **Work:** Choose limits for jobs/logs/cache/backups/sample files and protect retained assessments plus their inputs from pruning. Provide explicit cleanup previews.
  - **Done when:** Disk growth is bounded; cleanup cannot silently destroy evidence needed for retained runs; required new storage is not assumed free.

- [ ] **P8-T08 · Exercise operational failures** — **Owner:** Builder.
  - **Work:** Test read-only/unavailable storage, disk-full simulation, corrupted backup, invalid config, occupied port and repeated startup/shutdown.
  - **Done when:** Errors name the recoverable problem without selecting another port, corrupting data or reporting false success.

- [ ] **P8-T09 · Verify the complete offline workflow** — **Owner:** You + builder.
  - **Work:** Disconnect/block networking, start from the package, import evidence, document assumptions, assess, compare, export and restore.
  - **Done when:** All core workflows finish with no external request, paid key or cloud account; cached data remains visibly dated.

- [ ] **P8-T10 · Finish troubleshooting and cost safeguards** — **Owner:** Builder.
  - **Work:** Document common symptoms, safe recovery, source disablement, dependency updates and the rule that unavailable free services never trigger a paid fallback.
  - **Done when:** The runbook links commands to verified outcomes; no billing configuration is necessary and ongoing maintenance work is identified.

**Acceptance gates — pending:**

- [ ] **P8-G01** — Clean installation and full offline operation pass on the declared platform, keeping localhost:8002 and one job owner.
- [ ] **P8-G02** — Backup/restore, session invalidation, interrupted-job recovery and disk/permission/port-failure drills preserve data and report accurate status.
- [ ] **P8-G03** — Readiness/source-health separation, retention and zero-billable-runtime checks pass; the runbook is usable by the operator.

**Errors reduced:** Unrecoverable data, misleading health, unbounded disk usage, broken offline installation and surprise service dependencies.

**If verification fails:** Restore only a validated compatible backup; retain the old working package and a separate data copy until recovery is confirmed.

### Phase 9 — Release verification and handover · 20–30 hours

**Outcome:** Evidence-backed acceptance of the complete local version, with documented limits.

**Depends on:** P8-G01, P8-G02, P8-G03 and all earlier gates.

**Deliverables:** `release evidence; defect ledger; benchmark/soak results; demonstration guide; versioned release package.`

**Required purchases:** ₹0. Execute T01 → T10, then G01 → G03.

- [ ] **P9-T01 · Freeze the release candidate** — **Owner:** Builder.
  - **Work:** Record source revision, environment/lock hashes, schema/model versions, fixtures and configured modes/limits; separate demo data from the real package.
  - **Done when:** Every verification result identifies the candidate it tested; changes to that candidate trigger affected checks again.

- [ ] **P9-T02 · Run the full automated suite** — **Owner:** Builder.
  - **Work:** Run model, schema, migration, adapter, API, access-control, job and report tests in an isolated environment; verify each R01–R11 regression.
  - **Done when:** No release-blocking failures remain; diagnostics that reproduce a bug are not counted as successful product behavior.

- [ ] **P9-T03 · Execute operator acceptance end to end** — **Owner:** You + builder.
  - **Work:** Follow install/login → import → validate → assume → assess → compare → export → restart → restore using a representative fixture.
  - **Done when:** The operator can explain the inputs and results without editing source; missing evidence and uncertainty are understandable.

- [ ] **P9-T04 · Benchmark the agreed local workload** — **Owner:** Builder.
  - **Work:** Record hardware/runtime and event rates; measure a 100-asset, 10,000-sample case and cached dashboard requests across five browser tabs.
  - **Done when:** Provisional targets are assessment <10 s and dashboard p95 <300 ms; measure memory and responsiveness; missed targets require optimization or an explicitly revised tested capacity.

- [ ] **P9-T05 · Run a 30-minute fault and reconnect soak** — **Owner:** Builder.
  - **Work:** Mix repeated refresh, five clients, slow/disconnecting clients, imports, assessment jobs and bounded failures while observing queues, memory and worker heartbeat.
  - **Done when:** Client/task counts return to baseline and retained state stays within configured bounds; no duplicate jobs or unnoticed worker death occurs.

- [ ] **P9-T06 · Repeat clean-install, offline and restore drills** — **Owner:** Builder.
  - **Work:** Reinstall the release package in a clean location and repeat offline use, crash recovery and restoring a retained reference assessment.
  - **Done when:** Recovery evidence belongs to the final candidate rather than an earlier development build.

- [ ] **P9-T07 · Review accessibility and printed reports** — **Owner:** You + builder.
  - **Work:** Check keyboard focus/order, labels, narrow layouts, reduced motion, chart alternatives and print layout in the declared browsers.
  - **Done when:** Core tasks are usable without pointer-only interactions; printed numbers and selected-run metadata remain legible and correct.

- [ ] **P9-T08 · Review residual risks and actual costs** — **Owner:** You + builder.
  - **Work:** Check licenses, data/model assumptions, open defects, retention limits and all outbound destinations. Confirm no required paid account, key, trial or hosted service.
  - **Done when:** Known limitations have an owner and documented effect; unresolved issues affecting correctness, data loss or access block release.

- [ ] **P9-T09 · Create the release and handover package** — **Owner:** Builder.
  - **Work:** Tag the tested version locally and package code, locks, notices, runbook, sample data and a short demonstration script without private evidence.
  - **Done when:** A fresh operator can locate installation, tasks, tests, troubleshooting and rollback instructions; no secrets ship.

- [ ] **P9-T10 · Record acceptance and maintenance ownership** — **Owner:** You.
  - **Work:** Review the acceptance evidence and limitations; record whether local version 1 meets the agreed workflow and who checks backups/dependencies/source changes.
  - **Done when:** Release status reflects actual passed gates; future feature requests go into a separate backlog rather than silently expanding version 1.

**Acceptance gates — pending:**

- [ ] **P9-G01** — All 90 tasks and the 24 preceding phase gates have evidence, every R01–R11 repair is demonstrated, and no release-blocking correctness/security/data-loss defect remains.
- [ ] **P9-G02** — The frozen candidate passes operator, browser, numerical, load/soak, clean-install, offline and recovery checks at its documented capacity.
- [ ] **P9-G03** — The release package, limitations, ₹0 required-service boundary and maintenance responsibilities are accepted and recorded.

**Errors reduced:** Undetected regressions, unrealistic performance claims, incomplete handover and releases that cannot be reproduced.

**If verification fails:** Do not release a failing candidate; revert to the last tested package/database combination and keep the failure evidence.

The dependency chain is **baseline → contracts/storage/protection → evidence → mathematics → workflows → presentation → protection/reporting review → operations → release**. Access control begins in phase 2 before private or mutation routes; it is challenged again in phase 7. Testing and documentation accompany every task.

## Budget and schedule

Required purchases for the chosen local scope: **₹0 upfront and ₹0 recurring software/API/hosting fees**. This is an engineering budget, not a promise that hardware, electricity, internet or labor are free.

- Python, FastAPI, NumPy and SQLAlchemy: open-source packages running locally. Preserve license notices and check the final locked package inventory.
- SQLite: no managed database subscription; [SQLite is public domain](https://www.sqlite.org/copyright.html).
- Threat intelligence: free FIRST EPSS and CISA KEV, with local import/cache fallback. NVD is optional; its current terms and rate limit must be rechecked before enabling it.
- Frontend: local HTML/CSS/JS and a pinned Chart.js distribution; no runtime CDN dependence after phase 6.
- Reports: local files and browser printing; no paid PDF or email service.
- Tests and logs: local tools and files; no hosted CI or monitoring subscription required.
- Hosting/domain: localhost only, so no server rental or domain purchase.
- AI: not required for risk calculations, explanations or reports; no inference API, GPU rental or model subscription is part of the app.
- Backups: existing local storage. A second physical copy requires storage you already own or an additional purchase outside the ₹0 scope; same-disk backups do not protect against disk failure.

Keep optional integrations disabled by default. Do not configure payment methods, metered services or trial credits as dependencies. If a public feed becomes unavailable, use clearly dated cached/imported evidence and a degraded status; never switch automatically to a paid provider. Initial dependency downloads and later feed refreshes use your existing internet connection. The development assistant/editor you choose is a separate expense, not a CRQ runtime requirement.

The expanded task estimates total **172–264 focused development hours**. With approximately 20% contingency, plan for **207–317 hours**: about **11–16 weeks at 20 hours/week**, or **6–8 weeks at 40 hours/week**. This replaces the earlier 142–220-hour base estimate: the task review made migration, early access protection, model validation and recovery work explicit instead of leaving them hidden inside broad phases. These are planning estimates for one developer familiar with the stack, not measured effort or a deadline guarantee. Mathematical review and clean-install verification are the largest uncertainties. No labor rate has been assumed.

If sharing becomes necessary, a static sanitized demonstration can be an optional later deliverable. [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) supports static content on public repositories under GitHub Free; it does not run this FastAPI backend. Do not place real asset evidence in a public repository.

Free application hosting is not the durable storage plan: [Render's free-service documentation](https://render.com/docs/free) describes idle shutdown and ephemeral filesystems, which can discard a local SQLite database. Its free PostgreSQL database also expires after 30 days. Those limits are why local execution is the core recommendation. No hosted deployment was created or priced as a permanent guarantee.

## Verification limits and next implementation step

The architecture has been checked against the current source, the local runtime, reproduced fault cases and accessible official documentation. No live feed fetch, actual port-collision launch, real browser interaction, clean dependency installation, migration, load test or future acceptance gate was executed in this review. NVD's official developer pages returned no readable content; CISA's primary page returned 403, so the official CISA mirror was used to verify the data source and license.

Start implementation with P1-T01; finish P1-G01 through P1-G03 before P2-T01. Repair the data contracts and model before adding more animated dashboard behavior. A completed plan reduces ambiguity; the tests, reviews and recovery drills specified in each phase reduce errors. Neither this plan nor 10,000 Monte Carlo samples can guarantee zero bugs or perfectly accurate future losses.
