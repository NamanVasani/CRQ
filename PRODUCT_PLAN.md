# CRQ: product architecture and build plan (₹0, Option A)

**Status:** Stage 3 done (Gate G3 passed 2026-11-27). Stage 4 next; see docs/STAGE4_GUIDE.md. Written 19 November 2026.
**Budget:** ₹0 cash. Every tool is free or open source. Payment fees (Razorpay) apply only when a customer pays.
**Local address:** http://127.0.0.1:8002. **Start command:** `.venv/bin/python run.py`. Both stay fixed (see `../.cursor/rules/local-ports.mdc`).

Related documents:

- [ARCHITECTURE.md](ARCHITECTURE.md): the existing demo, which this plan replaces step by step.
- [COMPLETION_PLAN.md](COMPLETION_PLAN.md): the earlier plan for a local tool used by one person. Its detailed bug analysis (R01–R11) is still valid and is referenced below. For product direction, this file replaces it.

---

## 1. What CRQ is

CRQ shows small and mid-size Indian businesses their cyber risk **in rupees** and **what to fix first within their budget**.

```
Customer gives:  their assets + software versions (CSV or form)  +  "loss if hacked" estimates
CRQ adds:        public threat data (NVD, OSV, EPSS, CISA KEV) + its own ML model
CRQ calculates:  which holes affect them → expected yearly loss in ₹ → best fixes for their budget
Customer gets:   dashboard + PDF report + daily alerts + plain-language (Hindi/Gujarati) explanations
```

CRQ **does not** scan or attack anyone's systems, and it **does not** fix anything. It advises. The customer's own IT team applies the fixes.

### Honesty rules (they apply to every stage)

1. **Every finding gets exactly one label:** `affected`, `not_affected`, `possibly_affected` or `unknown`. Never say "safe" without proof.
2. **Unknown is never zero.** Unknown items are listed as "not assessed", not counted as zero risk.
3. **Every ₹ number can be explained.** Clicking any number shows its inputs, formula, data dates and assumptions.
4. **The AI explains numbers. It never creates them.** All maths happens in Python code.
5. **Demo data is always labelled.** Fake data never mixes with a real customer's data.

---

## 2. Target architecture

### 2.1 The big picture

```mermaid
flowchart TD
    subgraph Users
      B[Browser dashboard]
      T[Telegram / email alerts]
      C[CLI for imports]
    end

    subgraph App[FastAPI app — one process, port 8002]
      API[API routes + input validation]
      AUTH[Auth: users, orgs, roles]
      INV[Inventory: assets, software, CSV import]
      MATCH[Matching: software name → CPE/package, version → CVE]
      INTEL[Threat intel: NVD, OSV, EPSS, KEV]
      RISK[Risk engine: Monte Carlo FAIR]
      SCN[Scenarios + controls: phishing, ransomware, MFA, backups]
      PLAN[Budget planner]
      REP[Reports: HTML → PDF]
      ALERT[Alerts: daily KEV check]
      EXPL[AI explainer: Ollama, local]
      ML[ML scorer: exploit-prediction model]
      JOBS[Job runner + scheduler]
    end

    subgraph Storage
      DB[(SQLite + Alembic migrations)]
      FILES[data/: feed cache, models, reports, backups]
    end

    subgraph Offline[Offline data-science work]
      EDA[EDA notebooks]
      TRAIN[ML training pipeline]
    end

    B --> API --> AUTH
    C --> INV
    API --> INV & SCN & PLAN & REP
    JOBS --> INTEL --> DB
    INV --> MATCH --> DB
    INTEL --> MATCH
    DB --> RISK --> DB
    ML --> RISK
    SCN --> RISK
    RISK --> PLAN
    RISK --> REP
    JOBS --> ALERT --> T
    REP --> EXPL
    TRAIN --> FILES --> ML
    DB --> EDA
```

### 2.2 How one assessment flows

```
1. Customer logs in → creates organization → uploads assets CSV
2. Inventory saves assets + software rows (validated, duplicates removed)
3. Matching maps each software name to a known product (CPE / OSV package)
      → confident match: auto · low confidence: "please confirm"
4. Matching compares versions with each CVE's affected ranges
      → finding label: affected / not_affected / possibly_affected / unknown
5. Threat intel attaches CVSS, EPSS, KEV and our ML score to each finding
6. Customer answers control questions (MFA? backups? EDR?) and sets loss estimates
7. Risk engine runs N simulated years (seeded, reproducible)
      → per-asset and portfolio expected loss, P50, P95, loss curve (₹)
8. Assessment is saved as an IMMUTABLE snapshot (inputs hash, seed, model version, data dates)
9. Planner: customer enters fix costs + budget → best fix set and risk reduced
10. Report: dashboard + PDF; AI explainer writes plain-language text
11. Every day: scheduler refreshes feeds → if a NEW KEV entry hits their software → alert
```

### 2.3 Technology choices (all free)

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12 | The current 3.9 is end-of-life |
| Web/API | FastAPI + Pydantic | Already used; validation built in |
| Database | SQLite (WAL mode) via SQLAlchemy 2 + Alembic | Free, one file, easy backups; can move to Postgres later without rewriting code |
| Simulation | NumPy | Already used; fast |
| Background jobs | APScheduler + a `jobs` table | Free, runs in-process, no Redis needed |
| Frontend | HTML + vanilla JS + **local** Chart.js (no CDNs) | Simple; works offline |
| PDF | Browser print with a print stylesheet | ₹0, no PDF service |
| Passwords | argon2 (`argon2-cffi`) | Industry standard hashing |
| Name matching | RapidFuzz + scikit-learn TF-IDF (+ optional small sentence-transformers model) | Free, local |
| ML | pandas, scikit-learn, LightGBM | Free, standard in industry |
| Notebooks | Jupyter | Free |
| LLM | Ollama + a small local model (e.g. a 1–3B Qwen/Llama class model) | Free, runs on the Mac; data never leaves |
| Alerts | Telegram Bot API, Brevo free email | Free |
| Tests | pytest, Playwright (browser) | Free |
| CI | GitHub Actions | Free for this scale |
| Packaging | Docker + GitHub Container Registry | Free |
| Public demo | Oracle Cloud Always Free (ARM VM) | Free forever tier, enough RAM |
| Landing page | GitHub Pages | Free |
| Error tracking | Sentry free plan | Free |

### 2.4 Folder layout (target)

```text
CRQ/
  run.py                    # fixed 127.0.0.1:8002 launcher (unchanged command)
  app/
    main.py                 # app factory, lifespan, router registration
    config.py               # settings, paths, DATA_MODE (real|demo), NETWORK_MODE (online|offline)
    db/                     # engine, session, models, repositories
    auth/                   # users, orgs, roles, sessions, CSRF
    inventory/              # assets, software, CSV import + validation
    intel/                  # feed adapters: nvd.py, osv.py, epss.py, kev.py (+ cache)
    matching/               # name_matcher.py (NLP), version_matcher.py, labels
    risk/                   # distributions.py, simulate.py, aggregate.py, model_version
    scenarios/              # non-CVE scenarios + control questions
    planner/                # budget optimiser
    reports/                # report builder, templates, print CSS
    alerts/                 # daily KEV diff, telegram.py, email.py
    explain/                # Ollama client, prompt templates, number validator
    mlscore/                # loads trained model, scores CVEs
    jobs/                   # scheduler, job table, retries
    api/                    # routes per area (v1)
    web/static/             # index.html, js/, css/, vendor/chart.js
  ml/
    data/                   # raw + processed (git-ignored)
    features.py  train.py  evaluate.py
    models/                 # model files + model_card.md
  analytics/
    01_cve_eda.ipynb        # public portfolio notebook
  migrations/               # Alembic
  tests/                    # unit/, integration/, browser/, fixtures/
  docs/                     # methodology.md, user-guide.md, evidence/
  demo/                     # demo dataset + synthetic generator (separate DB)
  Dockerfile  docker-compose.yml
  requirements.txt  requirements-lock.txt  requirements-dev.txt
```

### 2.5 Database tables (target)

| Table | Holds |
|---|---|
| `organizations`, `users`, `memberships` | Who uses CRQ and their role (owner / analyst / viewer) |
| `assets` | System name, type, internet-facing, owner, loss estimates (low / likely / high ₹) |
| `software`, `asset_software` | Product + version installed on each asset |
| `product_matches` | Software → CPE/OSV package, confidence, confirmed by user? |
| `vulnerabilities` | CVE id, description, CVSS (versioned), CWE, published date |
| `vuln_ranges` | Affected version ranges per CVE per product |
| `intel_observations` | EPSS / KEV / CVSS values with source, fetched_at, last_success_at, status |
| `findings` | asset_software × CVE → label + evidence + first_seen |
| `scenarios`, `controls` | Non-CVE risks and the customer's existing protections |
| `assessments` | Immutable: input hash, seed, sample count, model version, data dates |
| `assessment_results` | Per-asset and portfolio mean / P50 / P95 / curve |
| `fix_options`, `plans` | Fix cost, risk reduced, chosen plan |
| `alerts` | What was sent, to whom, when |
| `jobs`, `audit_log` | Background work status; who changed what |

### 2.6 The corrected risk model (v2)

For each **finding** (an affected CVE on an asset) and each **scenario** (phishing, ransomware, etc.):

1. **Yearly event rate** `λ`: a documented, versioned heuristic built from KEV, EPSS, the ML score, internet exposure and controls. The user can see it and override it. EPSS is a 30-day probability, so any conversion to a yearly figure is shown and labelled "heuristic".
2. **Loss per event:** a PERT distribution from the customer's (low, likely, high) ₹. Constant if all three are equal (including 0). Negative or invalid input is rejected.
3. **Each simulated year:** `N ~ Poisson(λ)`, and the loss is the sum of N event losses.
4. **Portfolio:** add up the losses **inside each simulated year**, then take the mean, P50, P95 and curve. Never add P95s together.
5. **Controls** (MFA, backups, EDR, patching cadence) reduce `λ` or loss through documented factors taken from public research. They're shown as assumptions.
6. **Duplicate CVEs** are removed before calculating. There's no hidden 1% floor: residual risk is an explicit scenario.
7. **Reproducible:** an explicit seed plus an input hash give the same result. Monte Carlo error is reported.

**Budget planner:** each fix option has a cost (₹) and a risk reduction. The reduction is measured by re-simulating with the fix applied, using the same random numbers so the comparison is fair. The planner picks the set that reduces the most risk within the budget (0/1 knapsack, which is exact for small lists) and reports any assumption about fixes depending on each other.

---

## 3. Stages and tasks

**How to use this section.** Work in order. Inside a stage, do the tasks top to bottom. A task is done only when its **Done when** check passes and the evidence is saved in `docs/evidence/<stage>/`. Mark the box only then.

Legend: 🧪 = statistics/data science skill · 🤖 = ML/AI skill · 📊 = analytics skill · 🛠 = engineering skill

Time assumes about 20 hours a week.

---

### Stage 0: Setup and safety net · 1 week

**Goal:** nothing can be lost, and every change is tracked.

- [x] **S0-T1 · Back up the original.** Copy `evergreen.db` with SQLite's backup command plus all source files to `backups/2026-11-19-original/`. Record SHA-256 hashes.
  *Done when:* the backup opens separately, shows 11 assets and 5 CVEs, and its hashes match.
- [x] **S0-T2 · Start Git.** Run `git init`, write a proper `.gitignore` (databases, `.venv`, `data/`, `backups/`, `.env`, model files), and make the first commit "Original demo (by friend), unchanged".
  *Done when:* `git status` is clean and no database or secret is committed. 🛠
- [x] **S0-T3 · Create a private GitHub repo** and push to it.
  *Done when:* the code is visible on GitHub (private). 🛠
- [x] **S0-T4 · Upgrade Python to 3.12** in a new `.venv` (the start command stays `.venv/bin/python run.py`). Pin exact versions in `requirements-lock.txt`.
  *Done when:* the old tests pass on 3.12. 🛠
- [x] **S0-T5 · Set up pytest.** Move `test_risk.py` and `test_local_port.py` under `tests/` and run them with `pytest`.
  *Done when:* `pytest` shows all tests passing. 🛠
- [x] **S0-T6 · Write the ownership note.** Write `docs/ownership.md`: the original demo came from your friend, and you both agree in writing how CRQ is owned and continued.
  *Done when:* both of you agreed (a message or email is fine at this stage).

**Gate G0 ✅ passed 2026-11-19:** backup restores · Git + GitHub working · tests pass on Python 3.12.

---

### Stage 1: Clean foundation and bug fixes · 3–4 weeks

**Goal:** the same app, split into clean modules, with all known bugs fixed and tested.

- [x] **S1-T1 · Create the `app/` package** and move code out of `main.py` into `config`, `db`, `intel`, `risk`, `api`, `web`. Behaviour stays the same.
  *Done when:* the app runs on 8002 and the old tests still pass. 🛠
- [x] **S1-T2 · Add Alembic migrations.** The first migration matches the current tables, and the old DB upgrades cleanly.
  *Done when:* a copy of the original DB migrates with no data loss. 🛠
- [x] **S1-T3 · Separate demo from real data.** Add `DATA_MODE=real|demo`. The synthetic simulation runs only in demo mode, on `data/demo.db`. It never writes real intel (fixes R07).
  *Done when:* a test proves demo events never change real tables. 🛠
- [x] **S1-T4 · Write property tests for the risk maths** (using Hypothesis). Losses are never negative, and duplicate CVEs don't change results.
  *Done when:* the tests exist and **fail** on the old code (proving the bugs). 🧪
- [x] **S1-T5 · Fix the distributions.** Make PERT safe: constant when low = likely = high (including 0), reject negatives, NaN and infinity (fixes R02, R03).
  *Done when:* the zero-impact and negative-impact tests pass. 🧪
- [x] **S1-T6 · Deduplicate CVEs** before the probability maths (fixes R01).
  *Done when:* a duplicated CVE gives the same result as a single one. 🧪
- [x] **S1-T7 · Fix portfolio aggregation.** Sum the losses per simulated year, then take percentiles (fixes R08). Asset curves and summaries come from the same samples (fixes R06).
  *Done when:* the deterministic counterexample test passes. 🧪
- [x] **S1-T8 · Fix the CVSS parser** so it is version-aware (v4.0 / v3.1 / v3.0 / v2). Missing means `null`, not 0 (fixes R04).
  *Done when:* a v4-only fixture parses correctly. 🛠
- [x] **S1-T9 · Fix feed freshness.** Store `attempted_at` separately from `last_success_at`. A failed refresh never looks fresh (fixes R05, R10).
  *Done when:* the offline-failure test shows the old success time. 🛠
- [x] **S1-T10 · Fix the WebSocket.** Iterate over a snapshot of clients, clean up after every failure, and set send timeouts (fixes R09, R11).
  *Done when:* the connect-during-broadcast test passes. 🛠
- [x] **S1-T11 · Make health honest.** `/health/live`, `/health/ready`, and feed status reported separately.
  *Done when:* degraded feeds show as degraded, not `ok: true`. 🛠
- [x] **S1-T12 · Bundle frontend libraries locally.** Copy Chart.js locally (with its license), replace the Tailwind CDN with local CSS, and make the UI calm (no flashing animations).
  *Done when:* the page loads with Wi-Fi off. 🛠
- [x] **S1-T13 · Write `docs/methodology.md` v2** explaining the corrected model in plain words (section 2.6).
  *Done when:* someone non-technical can follow it. 🧪

**Gate G1 ✅ passed 2026-11-25:** all 11 known issues closed with tests · demo isolated · app works offline · methodology written.

---

### Stage 2: Inventory and data import · 2–3 weeks

**Goal:** real customers can enter their own systems easily.

- [x] **S2-T1 · Build the new tables** (`assets`, `software`, `asset_software`) through a migration. Loss estimates are stored as low / likely / high ₹.
  *Done when:* the migration and model tests pass. 🛠
- [x] **S2-T2 · Add CSV import with a downloadable template.** Validate every row and return a clear list of errors (block the import) and warnings (e.g. "row 7: version missing", imported as unknown). Enforce file size and row limits.
  *Done when:* the good, empty, malformed and duplicate fixtures all behave as expected. 🛠
- [x] **S2-T3 · Add inventory screens** to add, edit and delete assets and software in the browser.
  *Done when:* a browser test adds an asset end to end. 🛠
- [x] **S2-T4 · Add a guided questionnaire** for customers who don't know their versions ("Do you use Tally? Which version? Is your website on WordPress?").
  *Done when:* the answers create inventory rows marked "self-reported". 🛠
- [x] **S2-T5 · Add a data-quality panel** showing missing versions, missing loss estimates and unconfirmed matches as a coverage %.
  *Done when:* the panel numbers match the fixture expectations. 📊

- [x] **S2-T6 · Software table with catalogue (S2-T3 v2).** One row per installed software item (asset, vendor, software, version, data source, actions). Searchable software autocomplete from a small local catalogue, version suggestions for the chosen product, manual entry when not listed, an explicit "I don't know my version" choice, and add / edit / delete of many rows. Same validation as S2-T2; gaps show in the S2-T5 panel. CRQ never fills in a version by itself. No CVE matching (Stage 3).
  *Done when:* a browser test adds a catalogue product, a manual product and an "I don't know" row, edits one and deletes one, and the quality panel counts the unknown version. 🛠

**Gate G2 ✅ passed 2026-11-26:** a new user can import 100 assets from CSV in under 5 minutes, with clear errors.

---

### Stage 3: Threat intel and matching · 3–4 weeks

**Goal:** automatic, honest "which holes affect me" answers.

- [x] **S3-T1 · Write feed adapters** for NVD (free API key), OSV.dev, FIRST EPSS and CISA KEV. Each has a cache, back-off and a source date.
  *Done when:* recorded-response tests pass, and offline mode uses the cache with visible dates. 🛠
- [x] **S3-T2 · Schedule a daily refresh job** (APScheduler) that records each run in the `jobs` table.
  *Done when:* a refresh runs daily, and failures are visible with their reason. 🛠
- [x] **S3-T3 · Load affected version ranges** from NVD and OSV into `vuln_ranges`.
  *Done when:* Log4j CVE-2021-44228 has the correct range. 🛠
- [x] **S3-T4 · Build the version matcher.** Compare versions properly (not as text), and handle ranges with start/end, including/excluding. Output the 4 labels.
  *Done when:* a test table of at least 30 known cases (Log4j 2.14 → affected, 2.17.1 → not affected …) passes. 🛠
- [x] **S3-T5 · Build the name matcher** (rule-based first). Normalise vendor/product names and map common aliases.
  *Done when:* the matches are correct on a 50-row hand-labelled set. 🛠
- [x] **S3-T6 · Create findings and store the evidence:** which range, which source and date, and why the label was chosen.
  *Done when:* each finding shows its evidence in the UI. 🛠
- [x] **S3-T7 · Add OS-package handling.** Ubuntu, Debian and Red Hat style versions become `possibly_affected` unless a distro advisory confirms them.
  *Done when:* the backport fixture is labelled "possibly". 🛠

**Gate G3 ✅ passed 2026-11-27:** at least 30 version test cases pass · nothing unknown is labelled safe · works offline from cache.

---

### Stage 4: Risk engine v2 · 2–3 weeks

**Goal:** correct, explainable ₹ numbers, including non-CVE risk.

- [x] **S4-T1 · Write the λ (yearly rate) heuristic** v1 as code plus a document: inputs (KEV, EPSS, exposure, ML score later), formula, version number. The user can override it.
  *Done when:* each finding shows its λ and how it was built. 🧪
- [x] **S4-T2 · Add scenarios:** phishing, ransomware, stolen credentials, misconfiguration, supplier breach. Each has simple defaults from public reports, clearly labelled.
  *Done when:* scenarios appear in results separately from CVE risk. 🧪
- [x] **S4-T3 · Add the controls questionnaire** (MFA, backups, EDR, patch speed, training) and the documented reduction factors.
  *Done when:* turning on MFA visibly lowers the related risks, and the factor is shown. 🧪
- [x] **S4-T4 · Make assessments immutable snapshots** (input hash, seed, sample count, model version, data dates) and keep history.
  *Done when:* re-running the same inputs gives the same results; old results never change. 🛠
- [x] **S4-T5 · Add convergence and Monte Carlo error.** Compare 10k and 100k samples on reference cases and display the ± error.
  *Done when:* a convergence notebook is saved in `docs/evidence/`. 🧪
- [x] **S4-T6 · Add sensitivity analysis:** "which input changes the result most?" (a tornado chart).
  *Done when:* the chart appears for every assessment. 🧪📊
- [x] **S4-T7 · Add the "explain this number" panel:** inputs → formula → result for any ₹ figure.
  *Done when:* every number on the dashboard is clickable and explained. 🛠

**Gate G4:** hand-checked reference cases match · no negative or NaN results · every number is explainable.

---

### Stage 5: Data analytics, a public EDA notebook · 2 weeks 📊

**Goal:** a standalone portfolio piece for data-analyst roles, using the same data CRQ uses.

- [x] **S5-T1 · Build the dataset:** all NVD CVEs plus KEV plus EPSS history into one tidy table (`ml/data/processed/cves.parquet`).
  *Done when:* row counts and the date range are documented. 📊
- [x] **S5-T2 · Answer questions with charts** (charts and numbers built in `analytics/01_cve_eda.ipynb`; Naman's 2-line takeaways still to write):
  1. How many CVEs are published each year?
  2. What % of CVEs are ever exploited (in KEV)?
  3. How many days from publication to KEV, and is that getting faster?
  4. Which vendors and weakness types (CWE) are exploited most?
  5. Is CVSS severity a good predictor of exploitation? (Spoiler: weak. That's the point.)
  6. How does EPSS compare with KEV over time?
  *Done when:* each question has a chart, a number and a 2-line takeaway. 📊
- [ ] **S5-T3 · Publish it.** *(Publish kit built: `analytics/export_public.py`; publishing waits for Naman.)* Write a clean notebook `analytics/01_cve_eda.ipynb`, post it on Kaggle and in a separate public GitHub repo (CRQ itself is private), and write a LinkedIn post with 3 key findings.
  *Done when:* it's public and its link is in the README. 📊

**Gate G5:** the notebook runs top to bottom from scratch, and every claim is backed by a chart.

---

### Stage 6: ML exploit-prediction model · 3–4 weeks 🤖

**Goal:** your own model predicting "will this CVE be exploited?", evaluated honestly and used inside CRQ as a second opinion.

- [x] **S6-T1 · Define the problem.** *(N = 365 proposed; Naman confirms.)* The label is "added to KEV within N days of publication". Write down what counts as positive and why.
  *Done when:* the label definition is in `ml/models/model_card.md`. 🤖
- [x] **S6-T2 · Engineer features:** CVSS vector parts, CWE, vendor/product popularity, age, reference count and types (exploit links, advisories), and description text (TF-IDF). **Only data available at prediction time** (no leakage).
  *Done when:* a leakage checklist is passed and the features are documented. 🤖
- [x] **S6-T3 · Split by time.** Train on older CVEs and test on the newest year(s), never randomly.
  *Done when:* the split dates are recorded. 🤖
- [x] **S6-T4 · Build baselines:** CVSS-only, logistic regression, and **EPSS** (the industry model).
  *Done when:* the baseline scores are in a table. 🤖
- [x] **S6-T5 · Train the main model:** LightGBM with class-imbalance handling (class weights or focal loss) and tuning through time-series cross-validation.
  *Done when:* the model is saved with its version and training data dates. 🤖
- [x] **S6-T6 · Evaluate honestly** *(summary lines wait for Naman)* with PR-AUC, recall@top-k, precision@k, a calibration plot, and feature importance (SHAP). **Compare against EPSS even if we lose.**
  *Done when:* the evaluation report is in the model card, with weaknesses listed. 🤖
- [x] **S6-T7 · Integrate the model.** The `mlscore/` module loads it, and each finding shows "CRQ model: X%" next to EPSS. It's used in λ only as a documented, optional input.
  *Done when:* the UI shows both scores; with the model switched off, results are unchanged. 🤖🛠
- [x] **S6-T8 · Make retraining reproducible.** One command (`python -m ml.train`) rebuilds the model from raw data.
  *Done when:* a fresh rebuild reproduces the metrics within tolerance. 🤖

**Gate G6** *(all tasks built; ⏳ waiting for Naman's checks)*: a complete model card · time-split evaluation · comparison with EPSS · works inside CRQ.

---

### Stage 7: Product features · 4–5 weeks

**Goal:** a usable product for real companies.

- [x] **S7-T1 · Add accounts:** sign up and log in, argon2 passwords, secure cookies, CSRF protection, rate limits on login.
  *Done when:* auth tests pass and pages/API/WebSocket reject logged-out users. 🛠
- [x] **S7-T2 · Add organizations and roles** (owner / analyst / viewer). Every query is scoped to the user's organization.
  *Done when:* a test proves org A can never see org B's data. 🛠
- [x] **S7-T3 · Build the budget planner:** add fix options (cost ₹ + which findings/controls they address), enter a budget, and get the best set plus "₹ spent → ₹ risk reduced".
  *Done when:* the optimiser matches brute force on small cases, and results are shown with assumptions. 🧪🛠
- [x] **S7-T4 · Write the report:** a print-ready page (summary, top risks, fix plan, unknowns, assumptions, data dates), saved as PDF from the browser.
  *Done when:* the PDF looks right on A4 and includes the "not assessed" section. 🛠
- [x] **S7-T5 · Add assessment comparison:** "this month vs last month" and "before vs after the fix plan".
  *Done when:* the comparison view shows ₹ change per asset. 📊
- [x] **S7-T6 · Add exports:** CSV and JSON of findings and results.
  *Done when:* the exports re-import cleanly in tests. 🛠
- [x] **S7-T7 · Add backup and restore** from the UI or CLI (SQLite backup API, rotated copies).
  *Done when:* a restore drill on a copy succeeds. 🛠
- [x] **S7-T8 · Add the audit log:** who changed what and when.
  *Done when:* edits and imports appear in the log. 🛠

**Gate G7:** two separate orgs work safely side by side · the planner is verified · a report is produced end to end.

---

### Stage 8: Alerts and AI explanations · 2–3 weeks 🤖

**Goal:** CRQ becomes something people check weekly, in their own language.

- [x] **S8-T1 · Run a daily KEV diff:** new KEV entries × each org's findings lead to an alert.
  *Done when:* a fixture with a new KEV entry produces exactly one alert. 🛠
- [x] **S8-T2 · Send through Telegram and email** (Telegram bot, Brevo free). Users choose a channel, and repeats are suppressed.
  *Done when:* a test message arrives; no duplicates on re-run. 🛠
- [x] **S8-T3 · Add the Ollama explainer.** A local small model turns a finding plus its numbers into 2–3 plain sentences. Explanations are cached.
  *Done when:* explanations appear in the UI and report; the app works with Ollama off (falls back to template text). 🤖
- [x] **S8-T4 · Add a number guard.** Code checks that every number in the AI text exists in the input data. If not, it rejects the text and uses the template.
  *Done when:* a test with an invented number is rejected. 🤖
- [x] **S8-T5 · Add languages:** English, Hindi and Gujarati, chosen per user.
  *Done when:* a native speaker reviews 10 samples per language and finds them acceptable. 🤖 (built; samples ready, review ⏳)
- [x] **S8-T6 · Optionally upgrade the name matcher with NLP:** TF-IDF character n-grams or a small embedding model rank CPE candidates with confidence. Low confidence asks the user.
  *Done when:* accuracy on the 50-row (grow to 200) labelled set improves over rule-based, and the comparison is recorded. 🤖
  (Recorded on 230 rows: more accurate but 2 wrong matches on held-out rows, so kept only as "did you mean …?" suggestions.)

**Gate G8:** alerts are reliable · AI text never invents numbers · the app works fully without the AI.

---

### Stage 9: Packaging, CI and public demo · 2–3 weeks

**Goal:** anyone can install CRQ with one command or try it online.

- [x] **S9-T1 · Write a Dockerfile and docker-compose:** port 8002, a data volume, health check, and a non-root user.
  *Done when:* `docker compose up` works on a clean machine. 🛠 *(Built and tested in a container without a host port; ⏳ Naman's own `docker compose up` check.)*
- [x] **S9-T2 · Set up GitHub Actions** for lint, tests and Docker image builds on every push, and publish to GitHub Container Registry.
  *Done when:* the badge is green and the image can be pulled (publicly only once the code is made public, since the image contains the source). 🛠 *(CI green on PR #71; image published privately from main; ⏳ Naman's check.)*
- [ ] **S9-T3 · Deploy a public demo on Oracle Always Free:** demo mode only (never real customer data), HTTPS through a free method, nightly reset.
  *Done when:* the demo URL works and resets nightly. 🛠 *(Demo mode, Caddy HTTPS, nightly reset and the deploy guide are built and tested locally; ⏳ Naman: Oracle sign-up and deploy, then the link.)*
- [ ] **S9-T4 · Connect Sentry** (free plan) with error reporting. No personal data is sent.
  *Done when:* a test error appears in Sentry. 🛠 *(Built and tested with a fake transport; ⏳ Naman: Sentry sign-up, DSN in `.env`, `python -m app.monitoring --test`.)*
- [ ] **S9-T5 · Build the landing page on GitHub Pages** (in a separate small public repo, because Pages is free only for public repos): what CRQ does, screenshots, demo link, install command, a 2-minute video.
  *Done when:* it's live. 🛠 *(Page ready in `site/` with publishing steps; ⏳ Naman: public repo + Pages, video, demo link.)*
- [ ] **S9-T6 · Polish the documentation:** README, user guide, methodology, model card, security notes and license choice.
  *Done when:* a friend installs and uses CRQ from the docs alone. 🛠 *(README, INSTALL, USER_GUIDE, SECURITY and LICENSE_CHOICES written; ⏳ Naman: license choice and the friend test.)*

**Gate G9:** clean install works · CI is green · the public demo is live · docs are complete.

---

### Stage 10: Launch and validation · ongoing

**Goal:** prove real people need it. This is what turns a project into a product and a CV standout.

- [ ] **S10-T1 · Interview 10 people:** CAs, IT auditors, IT heads of small companies. Ask about pain, current method (Excel?) and willingness to pay.
  *Done when:* notes for all 10 are in `docs/research/`. *(Interview script and a privacy-safe notes template are ready; ⏳ Naman: the 10 interviews.)*
- [ ] **S10-T2 · Get 2–3 pilot users** who run CRQ on their own (or anonymised) data.
  *Done when:* each pilot produces one report and gives feedback. *(Pilot guide, feedback form and an offline CSV anonymiser `python -m app.inventory.anonymise` are ready; ⏳ Naman: find and run the pilots.)*
- [ ] **S10-T3 · Fix the top problems the pilots found.**
  *Done when:* the top 5 issues are closed. *(⛔ Blocked until pilots report problems; issue template and ranking rule ready. No problems were invented.)*
- [ ] **S10-T4 · Publish 3 LinkedIn posts:** the EDA findings, the ML model vs EPSS, and the CRQ launch.
  *Done when:* they're posted. *(3 drafts with numbers from the evidence are ready; ⏳ Naman: rewrite, add links, post.)*
- [ ] **S10-T5 · Decide on payment.** Only if a pilot wants to pay, set up Razorpay (₹0 setup; a % fee per payment).
  *Done when:* a decision is recorded. *(Options and evidence table ready in `docs/research/decision.md`; no payment set up; ⏳ Naman decides. Gate G10 not passed.)*

**Gate G10:** at least 2 real users have used CRQ · feedback recorded · next-step decision made.

---

## 4. Summary

| Stage | Name | Weeks | Main skill |
|---|---|---|---|
| 0 | Setup and safety net | 1 | 🛠 |
| 1 | Clean foundation and bug fixes | 3–4 | 🧪🛠 |
| 2 | Inventory and data import | 2–3 | 🛠📊 |
| 3 | Threat intel and matching | 3–4 | 🛠 |
| 4 | Risk engine v2 | 2–3 | 🧪 |
| 5 | Public EDA notebook | 2 | 📊 |
| 6 | ML exploit-prediction model | 3–4 | 🤖 |
| 7 | Product features | 4–5 | 🛠🧪 |
| 8 | Alerts and AI explanations | 2–3 | 🤖 |
| 9 | Packaging, CI and public demo | 2–3 | 🛠 |
| 10 | Launch and validation | ongoing | — |
| | **Total** | **24–32 weeks** (about 6–8 months at 20 h/week) | |

**Shortcut for a faster CV:** Stage 5 (EDA) needs only public data and can run **in parallel** with Stages 1–3.

### Definition of "Option A complete"

CRQ is complete when a stranger can:

1. install it with one command, or open the public demo,
2. sign up and import their assets from CSV,
3. see honest findings (4 labels) with evidence,
4. get correct ₹ risk numbers that they can click to explain,
5. pick the best fixes for their budget,
6. download a PDF report in English, Hindi or Gujarati,
7. receive alerts when a new exploited hole affects them,

all with **₹0 spent**, and with at least 2 real users having tried it.

---

## 5. Known risks to this plan

| Risk | What we do |
|---|---|
| NVD API is slow or rate-limited | Daily cached download; OSV.dev as a second source |
| Oracle Free has no capacity in the Mumbai region | Try another region, or run the demo locally and record a video |
| ML model performs worse than EPSS | Report it honestly; it's still valuable learning and an interview story |
| Customers don't know their versions | Guided questionnaire (S2-T4) plus "self-reported" labels |
| Customers' loss estimates are guesses | Show ranges, sensitivity (S4-T6) and clear assumptions |
| Unclear ownership with the friend | S0-T6 before any public release |
| Free plans change their terms | Every external service is optional; the core runs fully local |
