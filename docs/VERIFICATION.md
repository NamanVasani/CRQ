# CRQ architecture-review evidence

Review date: 7 November 2026, Asia/Kolkata. This file distinguishes observed behavior from planned checks. See [the completion plan](../COMPLETION_PLAN.md) for the target design.

Task-level revision: the plan now contains 90 implementation tasks and 27 acceptance gates. All remain pending. The second review re-ran the isolated baseline checks and found the same 11 issue observations, the same source hashes and an unchanged original database. No application repair is claimed by this documentation update.

## Commands executed

From the CRQ directory:

```sh
.venv/bin/python --version
.venv/bin/python -m pip check
.venv/bin/python test_risk.py
.venv/bin/python test_local_port.py
.venv/bin/python docs/verify_baseline.py
```

Observed Python: 3.9.6. Dependency consistency check: no broken requirements. Existing test coverage: two assert-based checks in `test_risk.py`, one unittest in `test_local_port.py`; all passed. The port test mocks Uvicorn and verifies launcher arguments; it does not prove actual socket-binding behavior.

[baseline-verification.json](baseline-verification.json) records source hashes, detailed observations and the original database hash. [verify_baseline.py](verify_baseline.py) reproduces the observations with no additional dependency installation. It uses a temporary SQLite database, overrides `DATABASE_URL` before importing the application, and blocks external requests during probes. It never launches the production server.

The report contains five PASS entries, 11 ISSUE entries and four OBSERVED entries. An ISSUE is a reproduced defect or mathematical counterexample, not a passing release test. The harness exits successfully if it can finish and its basic checks pass; **exit code zero does not mean CRQ is release-ready**. This script captures the current implementation. Replace its defect probes with desired-behavior regression tests as the application is repaired; it is not the future release suite.

## Source locations supporting the plan

- `main.py:24`: 10,000 iterations and seeded synthetic state.
- `main.py:88`: SQLite engine and global clients/status.
- `main.py:110`: CVE extraction without deduplication.
- `main.py:122`: public feed functions; `fetch_cvss` at line 134 only tries v3.1/v3.0/v2.
- `main.py:145`: PERT division by span; constant distributions unhandled.
- `main.py:153`: implicit minimum probability, heuristic rates and loss model.
- `main.py:190`: sequential feed requests, broad exception handling.
- `main.py:212`: refresh overwrites timestamps and current asset results.
- `main.py:250`: session reset restores baseline and clears flags.
- `main.py:281`: synthetic drift updates ALE/P50/P95 without updating curves.
- `main.py:297`: event description mutates EPSS/KEV values.
- `main.py:330`: synthetic event mutation and enforced increase heuristic.
- `main.py:358`: dashboard serialization; `aggregate_p95` adds marginal P95s.
- `main.py:401`: broadcast iterates a live mutable set across awaits.
- `main.py:411`: dashboard pushes update `last_poll`.
- `main.py:417`: real refresh happens before the repeating synthetic loop.
- `main.py:452`: background-task lifecycle.
- `main.py:477`: health returns `ok: true` regardless of degraded state.
- `main.py:482`: initial socket send occurs before cleanup protection.
- `index.html:7`: runtime CDN scripts.
- `index.html:115`: asset rendering never removes rows missing from a new snapshot.
- `index.html:170`: update rendering and client-side event tracking.
- `index.html:197`: initial fetch lacks error handling; fixed-delay reconnect follows.
- `run.py:5`: localhost 8002 with development reload.
- `requirements.txt:1`: broad dependency version bounds.

Line locations refer to the source hashes in the diagnostic JSON, not future refactored files. Static observations such as missing row removal were read from code, not reproduced in a browser.

## Independent mathematical check

Two vectors each have 1,000 annual-loss samples. Asset A loses 100 in samples 0–39; asset B loses 100 in samples 40–79; all other samples are zero. Each asset's P95 is zero, but the sum has 80 positive samples and P95 = 100. Therefore summing asset P95s is not a generally correct portfolio P95 operation. This counterexample does not claim that a particular real portfolio has this dependence structure.

The proposed compound-loss mean and variance checks follow directly from conditioning on a Poisson event count and independent event losses. They validate numerical implementation under the assumptions; they do not validate the assumptions against real-world loss data.

## External-source verification

- [FIRST FAQ](https://www.first.org/epss/faq): EPSS's 30-day horizon, absence of organization-specific context, free access and attribution guidance.
- [FIRST data documentation](https://www.first.org/epss/data): daily publication, small-batch API versus bulk-file access.
- [Official CISA KEV mirror](https://github.com/cisagov/kev-data): public JSON/CSV, source relationship, synchronization and CC0 licensing. Primary cisa.gov catalog page was blocked with HTTP 403 during browsing.
- [Python version status](https://devguide.python.org/versions/): Python 3.9 end-of-life; supported upgrade choices.
- [SQLite use cases](https://www.sqlite.org/whentouse.html) and [copyright](https://www.sqlite.org/copyright.html): suitability for local storage and public-domain distribution.
- [FastAPI documentation](https://fastapi.tiangolo.com/) and [Alembic documentation](https://alembic.sqlalchemy.org/en/latest/): framework and migration-tool roles. Proposed exact dependency versions are not yet compatibility-tested.
- [Render free services](https://render.com/docs/free): idle shutdown, ephemeral disk, free database expiry and usage limits.
- [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages): free public-repository static hosting, not Python backend hosting.
- [NVD developer documentation](https://nvd.nist.gov/developers/start-here): attempted, but no readable content returned. No current rate-limit number or permanent free-service promise is asserted. Treat NVD as optional and reverify before enabling the adapter.

Official documentation access is not a live API integration test. No availability or service-lifetime guarantee is implied.

## Known-issue traceability

These R identifiers refer to the 11 previously reproduced observations. Task and gate references must resolve to the authoritative checklist in `COMPLETION_PLAN.md`. A mapping is not proof that a repair has passed.

- **R01 — Duplicate CVE inflation:** repair P2-T05 and P4-T09; verify P4-G02. Evidence must show that repeating/reordering an association cannot change model inputs or results.
- **R02 — Zero-impact crash:** repair P4-T03; verify P4-G01. Zero/constant losses must produce valid outputs without division by zero.
- **R03 — Negative losses:** repair P2-T05 and P4-T02; verify P4-G01. Reject negative/nonfinite amounts in both boundary schemas and the engine.
- **R04 — CVSS v4 read as zero:** repair P3-T04; verify P3-G01. The v4-only fixture must preserve its score/version; missing data stays unknown.
- **R05 — Failed refresh renews timestamps:** repair P3-T02 and P3-T06; verify P3-G02. Cached evidence retains source age after failures.
- **R06 — Drift changes results without curves:** repair P4-T06 and P6-T02; verify P4-G02 and P6-G01. Every summary and curve derives from the same saved sample distribution.
- **R07 — Synthetic events mutate source evidence:** repair P2-T04, P2-T07 and P6-T09; verify P2-G02 and P6-G03. Legacy values are unverified; demo writes cannot reach assessment data.
- **R08 — Incorrect portfolio P95 aggregation:** repair P4-T06 and P4-T09; verify P4-G02. Aggregate annual samples, including non-duplicated shared losses, before calculating P95.
- **R09 — Client-set mutation interrupts broadcast:** repair P6-T06; verify P6-G02. Joining/disconnecting clients cannot invalidate active iteration.
- **R10 — Dashboard push impersonates feed refresh:** repair P3-T02 and P6-T02; verify P3-G02 and P6-G01. Dashboard, assessment and source timestamps remain independent.
- **R11 — Failed initial socket send leaks a client:** repair P6-T06; verify P6-G02. Cleanup covers initial send and every subsequent failure path.

## Gaps made explicit in the second review

These are newly specified planning requirements, not additional reproduced runtime defects. They close omissions or ambiguities in the earlier broad phase descriptions.

- **C01 — Mixed legacy provenance:** P2-T04, P2-G02. Preserve old records as legacy-unverified; do not turn synthetic EPSS/KEV/ALE into verified evidence during migration.
- **C02 — Offline and demo were conflated:** P2-T03, P2-T07, P6-T09, P6-G03. Network mode and data mode are independent; demo has separate storage.
- **C03 — CVE applicability and incomplete coverage:** P2-T05, P5-T02, P5-T04, P5-G03. Known CVE IDs or software versions alone do not establish applicability; missing scenarios do not imply zero risk.
- **C04 — Private reads and bootstrap needed protection early:** P2-T08, P2-G03, P7-T03, P7-G01. Protect new private routes before phase 5, not only at the final security review.
- **C05 — Jobs could change inputs while queued:** P5-T05, P5-G02. Freeze exact inventory/scenario/evidence versions at submission.
- **C06 — Cancellation, queue saturation and duplicate startup:** P2-T09, P5-T06, P8-T05, P8-G02. Bound work, respect actual worker completion and preserve interrupted state.
- **C07 — Resource and decompression limits:** P3-T08, P4-T02, P7-T04, P7-G02. Reject oversized work before allocation; never silently truncate financial losses.
- **C08 — Shared losses could be counted twice:** P4-T01, P4-T06, P4-G02. A shared scenario owns unique dollar components; reconcile allocated asset losses with portfolio totals.
- **C09 — Health mixed process, worker and feed state:** P8-T06, P8-G03. An offline/cache-usable app can be ready despite a source outage; a dead required worker cannot be ready.
- **C10 — Credential recovery and restored sessions:** P7-T01, P7-G01, P8-T04, P8-G02. Local recovery preserves data and revokes old sessions; restored backups do not revive access tokens.
- **C11 — Pruning could destroy reproducibility:** P3-T06, P4-T08, P8-T07, P8-G03. Retain inputs/model versions needed by every retained assessment.
- **C12 — Offline install promise needed a platform boundary:** P1-T04, P8-T02, P8-G01. Distinguish offline runtime from a tested platform-specific offline installation bundle.
- **C13 — Launcher tests assumed development reload forever:** P2-T10, P8-T01, P2-G01. Keep port 8002 while testing normal one-worker mode and explicit development reload separately.
- **C14 — Missing handover and ongoing ownership:** P9-T09, P9-T10, P9-G03. Deliver a usable release package and name responsibility for backups, dependencies and source changes.
- **C15 — Estimates hid work and documents could drift:** P1-T09, P9-T01, P9-G03. Track task evidence, freeze release candidates and generate visual tasks from the canonical Markdown. Revised base effort is 172–264 hours, replacing 142–220.

## Full-workflow coverage

- **W01 — Install, launch and authenticate:** P2-T01, P2-T03, P2-T08, P8-T01; P8-G01.
- **W02 — Import and maintain inventory:** P5-T02, P5-T03, P6-T03; P5-G01.
- **W03 — Fetch/import and explain evidence:** P3-T01 through P3-T10; P3-G01, P3-G02, P3-G03.
- **W04 — Define assumptions and compute valid risk:** P4-T01 through P4-T10, P5-T04; P4-G01, P4-G02, P4-G03.
- **W05 — Save, revisit and compare assessments:** P5-T05 through P5-T08, P6-T05; P5-G02, P5-G03.
- **W06 — Review live UI state safely:** P6-T01 through P6-T10; P6-G01, P6-G02, P6-G03.
- **W07 — Export a traceable report:** P7-T05, P7-T06, P7-T08; P7-G03.
- **W08 — Operate offline and recover:** P8-T02 through P8-T09; P8-G01, P8-G02, P8-G03.
- **W09 — Isolate demonstration data:** P2-T04, P2-T07, P6-T09; P2-G02, P6-G03.
- **W10 — Release and maintain within budget:** P7-T09, P8-T10, P9-T01 through P9-T10; P9-G01, P9-G02, P9-G03.

## Checking and maintaining the three deliverables

`COMPLETION_PLAN.md` is the authoritative task checklist. `VERIFICATION.md` maps requirements and findings to evidence. `CRQ-review.html` is a self-contained generated view; changing its display never completes an implementation task.

From CRQ, after editing the plan or this evidence document:

```sh
.venv/bin/python docs/build_review.py
.venv/bin/python docs/verify_plan.py
```

The plan checker validates phase/task/gate IDs, dependency order, nonempty task work/checks, issue/workflow mappings, cost/effort consistency, generated HTML freshness, all 117 rendered checklist entries, local links and recorded application/database hashes. Its structural checks cannot prove that implementation assumptions are correct or that future tests pass. Editing application files later will intentionally require a new baseline review rather than silently accepting the old hashes.

Re-running the isolated baseline probes during this revision produced the same 20 observations: five PASS, 11 ISSUE and four OBSERVED, with no verification-harness failure. `pip check` again found no broken dependency requirements. None of these observations closes an implementation task.

The documentation consistency checker passed 171 distinct structural assertions, including all 90 task IDs, 27 gate IDs, 11 issue mappings, 15 clarified requirements, 10 workflow mappings, dependency order, estimates, local links and generated-document hashes. The current application/test source hashes and the original database hash still match the baseline.

The generated review JavaScript passed syntax and behavior checks against a DOM model parsed from the actual HTML: four section tabs, initial 90/27 counts, exact task search, unmatched search, gate search, linked-task navigation with search reset/focus, expand/collapse, and print reveal/restoration. These checks do not establish visual browser correctness. A real headless Chromium preview was attempted but exited before rendering because macOS denied its Mach-port bootstrap operation; no screenshot or browser-layout validation was obtained. The application itself was not launched for these report checks.

## Pending release evidence

Every implementation task and gate in phases 1–9 is pending. Clean installation, migration/restore, source parser fault tests, formal model regressions, application-browser interaction, authentication and cross-origin rejection, offline styling, rate-limit behavior, real port conflicts, performance targets and soak tests must be demonstrated during implementation. No percentage reduction in defects has been measured or claimed.

The expanded estimates sum to 172–264 hours before contingency, or approximately 207–317 hours including 20%. They are not deadlines or evidence of completed work. External-source findings above remain the original dated documentation checks; this revision does not claim a fresh live API integration test or newly verified NVD limits.
