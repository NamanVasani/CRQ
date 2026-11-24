# Stage 1 guide: clean foundation and bug fixes

**Goal:** keep the same app, but split it into clean parts, fix all 11 known bugs, and prove every fix with a test.
**Time:** about 3–4 weeks at 20 hours a week.
**Starts after:** Gate G0, passed on 19 Nov 2026.

## How we work in this stage

Stage 1 is mostly coding, so the roles are:

| Who | Does what |
|---|---|
| **Claude (builder)** | Says in plain words what it will do, then does one step at a time, runs the checks, saves the evidence and commits. |
| **You (owner)** | Read the "What and why" part of each task, run the **Your check** commands, and answer the **Understand it** questions. If you can't answer them, ask before moving on. |

A task is done only when **your check passes** and its **PR is merged**.

### The PR flow for every task (policy from 22 Nov 2026)

> **Pull Request (PR)** = "here are my changes on a separate copy (a *branch*); check them before they join the main code."
> **Analogy:** solve on rough paper, check it, then copy it into the final answer sheet.

| Step | What happens | Command (for learning) |
|---|---|---|
| 1. Branch | Make a separate copy of the latest `main` for this task | `git switch -c s1-t1-refactor` |
| 2. Work | Change code, run tests, write evidence, tick the task | `.venv/bin/python -m pytest` |
| 3. Push | Upload the branch to GitHub | `git push -u origin s1-t1-refactor` |
| 4. Open PR | Ask to merge, with a description of what, why and the checks | `gh pr create` |
| 5. Check PR | Read the changes, re-run tests on the branch, confirm no `.db` or secrets, confirm it's mergeable | `gh pr diff`, `gh pr view` |
| 6. Merge | Changes join `main`, the branch is deleted | `gh pr merge --squash --delete-branch` |
| 7. Update | Bring the local `main` up to date | `git switch main && git pull` |
| 8. Next | Only now start the next task | — |

You can see every PR on GitHub: **NamanVasani/CRQ → Pull requests → Closed**.

> **Test counts:** the "expect: N passed" numbers in each task were correct **when that task was merged**. Later tasks
> added tests, so today some `-k` filters match more (e.g. `-k demo` → 12), and the full suite is **73 passed**.

## Golden rules for this stage

1. **Same behaviour first.** S1-T1 changes the **structure**, not the results. Bugs are fixed later, one task at a time.
2. **Test first, then fix.** For every bug we first write a test that **fails** (proving the bug exists), then fix the code until it **passes**.
3. **One task = one branch + one Pull Request (PR).** The PR is checked and merged **before** the next task starts. If something breaks, we can undo exactly that PR.
4. **Run `.venv/bin/python -m pytest` before and after every task.** The number of passing tests may only go **up**.
5. **Never touch `backups/`.** Never commit `*.db`.
6. **The start command never changes:** `.venv/bin/python run.py` on 127.0.0.1:8002.
7. **Explain every number.** If a fix changes a risk result, the evidence must say why the new number is more correct.

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S1-T1 | Split `main.py` into an `app/` package | Claude builds · you check | ✅ PR #2 |
| S1-T2 | Database migrations (Alembic) | Claude builds · you check | ✅ PR #3 |
| S1-T3 | Separate demo data from real data | Claude builds · you check | ✅ PR #4 |
| S1-T4 | Tests that expose the maths bugs | Claude builds · you check | ✅ PR #5 |
| S1-T5 | Safe loss distributions (zero and negative) | Claude builds · you check | ✅ PR #6 |
| S1-T6 | Remove duplicate CVEs | Claude builds · you check | ✅ PR #7 |
| S1-T7 | Correct portfolio P95 and curves | Claude builds · you check | ✅ PR #8 |
| S1-T8 | Version-aware CVSS parser | Claude builds · you check | ✅ PR #9 |
| S1-T9 | Honest feed freshness | Claude builds · you check | ✅ PR #10 |
| S1-T10 | Stable WebSocket | Claude builds · you check | ✅ PR #11 |
| S1-T11 | Honest health check | Claude builds · you check | ✅ PR #12 |
| S1-T12 | Works without internet (local CSS and JS) | Claude builds · you check | ✅ PR #13 |
| S1-T13 | Methodology document v2 | Claude writes · **you review** | ✅ PR #14, #15 (CVSS decision) · line-by-line review continues |

## The 11 known bugs and where they get fixed

These were found in the 7 November review (`docs/VERIFICATION.md`).

| ID | Bug in simple words | Fixed in |
|---|---|---|
| R01 | The same CVE listed twice makes the risk look bigger | S1-T6 |
| R02 | A business impact of 0 crashes the program | S1-T5 |
| R03 | A negative impact gives a negative loss (impossible) | S1-T5 |
| R04 | New CVSS v4 scores are read as 0 | S1-T8 |
| R05 | A failed data download still looks "fresh" | S1-T9 |
| R06 | Loss numbers move but their charts don't | S1-T7 |
| R07 | Fake demo events overwrite real threat data | S1-T3 |
| R08 | Portfolio P95 is calculated the wrong way | S1-T7 |
| R09 | A new browser connecting can crash the live updates | S1-T10 |
| R10 | "Last updated" changes without new data | S1-T9 |
| R11 | A browser that fails to connect stays stuck in the list | S1-T10 |

---

## S1-T1 · Split `main.py` into an `app/` package

**What and why.** Today all the code (database, downloads, maths, simulation, website) is in **one 491-line file**. That's hard to read, hard to test and easy to break. We'll move each kind of code into its own file. **Nothing should behave differently.**

> **Analogy:** a house where the kitchen, bedroom and bathroom are all one room. We build walls without throwing away any furniture.

**Where each part goes**

| Today in `main.py` | Moves to | Contains |
|---|---|---|
| Settings (`DATABASE_URL`, feed URLs, `ITERATIONS`, seeds) | `app/config.py` | All settings in one place |
| `Asset`, `CVEIntel`, engine, `seed_assets` | `app/db/` (`models.py`, `session.py`, `seed.py`) | Database tables and connection |
| `http_json`, `fetch_epss`, `fetch_kev`, `fetch_cvss`, `collect_live_intel` | `app/intel/feeds.py` | Downloading threat data |
| `pert`, `quantify_risk` | `app/risk/engine.py` | The risk maths |
| `refresh_risk`, `dashboard_payload` | `app/services/assessment.py` | Running an assessment and building the dashboard data |
| `build_session_plan`, `apply_drift`, `apply_event`, `EVENT_TEMPLATES`, … | `app/demo/simulation.py` | Fake demo events (isolated properly in S1-T3) |
| `broadcast`, `push_dashboard`, `live_feed_loop`, `/ws` | `app/api/live.py` | Live updates to the browser |
| `/`, `/api/dashboard`, `/health` | `app/api/routes.py` | Web pages and API |
| `lifespan`, `app = FastAPI(...)` | `app/main.py` | Puts everything together |
| `index.html` | `app/web/index.html` | The dashboard page |

`main.py` stays as a **one-line bridge** (`from app.main import app`), so `run.py` and the start command don't change.

**Steps (Claude)**
1. Create the folders and empty `__init__.py` files.
2. Move one area at a time, running pytest after each move.
3. Point the tests at the new locations (`from app.risk.engine import quantify_risk`).
4. Start the app and compare `/api/dashboard` before and after. The structure must be identical.

**Your check**
```sh
cd ~/Desktop/PROJECT/CRQ
.venv/bin/python -m pytest -v          # expect: 3 passed
wc -l main.py                           # expect: a few lines only
ls app                                  # expect: config.py db intel risk services demo api web main.py (later tasks add clock.py and state.py)
.venv/bin/python run.py                 # open http://127.0.0.1:8002 → dashboard works → Ctrl + C
```

**Understand it**
- Why is it safer to move code first and fix bugs later, rather than both at once?
- Which file would you open to change how risk is calculated?

**If something goes wrong:** `git restore .` (undoes uncommitted changes) or `git revert <commit>` (undoes a saved step). The backup is untouched.
**Evidence:** `docs/evidence/S1/S1-T1-refactor.md`, including the before and after API comparison.

---

## S1-T2 · Database migrations with Alembic

**What and why.** Today the app creates tables with `create_all`. That can **create** tables, but it can't **change** them later (add a column, rename something) without deleting data. **Alembic** is the standard free tool that records every database change as a numbered step, so the database can be upgraded safely.

> **Analogy:** software updates for your database. Each update is numbered, applied in order, and can be undone.

**Steps (Claude)**
1. Add `alembic` to `requirements.txt` and the lock file.
2. Set up `migrations/` and write migration **0001**, which matches today's tables exactly.
3. Test it on a **copy** of the original database (never the real one): upgrade, then check that all rows are still there.

**Your check**
```sh
.venv/bin/python -m pytest -v                # 12 passed (6 new migration tests)
.venv/bin/python run.py                      # run once: stamps your database → open the dashboard → Ctrl + C
.venv/bin/python -m alembic current          # now shows: 0001 (head)
```
Expected: 12 tests pass, the dashboard works, and `alembic current` shows `0001 (head)`. (Before the app's first run on this version, `alembic current` shows nothing, because your database hasn't been stamped yet.)

**Understand it**
- Why must migrations be tested on a copy first?

**Evidence:** `docs/evidence/S1/S1-T2-migrations.md`

---

## S1-T3 · Separate demo data from real data (fixes R07)

**What and why.** The fake "live" events change the **real** EPSS values in the database. For example, a real 0.20 became a fake 0.271. In a product that's dangerous: a customer could see fake numbers as real ones.

We add **`DATA_MODE`**:
- `real` (default): no fake events, ever.
- `demo`: fake events run on a **separate file**, `data/demo.db`.

> **Analogy:** a practice exam paper and the real exam paper, kept in different drawers so they can never mix.

**Steps (Claude)**
1. Write a test that **fails today**: run a demo event, check the real table, and see that it changed.
2. Add `DATA_MODE` to `app/config.py`, and point demo mode at `data/demo.db`.
3. Simulation changes only in-memory "overlay" values, never stored intel.
4. Show a clear **"DEMO DATA"** label on the dashboard in demo mode.

**Your check**
```sh
.venv/bin/python -m pytest -v              # expect: 22 passed
.venv/bin/python -m pytest -v -k demo      # expect: 11 passed (10 demo-isolation tests + 1 demo-database migration test)
DATA_MODE=demo .venv/bin/python run.py     # amber "DEMO DATA" label; fake alerts appear within ~30 s → Ctrl + C
.venv/bin/python run.py                    # real mode: no label, no alerts, numbers stay still → Ctrl + C
```
Demo mode creates `data/demo.db` the first time (git-ignored). Your real `evergreen.db` is never used in demo mode.

**Good to know:** the `evergreen.db` handed over on 19 Nov already had 3 fake alerts saved in it (from demo cycle 1347; the old app was stopped mid-session). The first real-mode run recalculates every asset and clears them.

**Understand it**
- Why is mixing fake and real data worse than having no data?

**Evidence:** `docs/evidence/S1/S1-T3-demo-isolation.md`

---

## S1-T4 · Tests that expose the maths bugs (property tests)

**What and why.** Normal tests check **one example**. **Property tests** (with the free tool **Hypothesis**) check a **rule** against hundreds of random inputs, for example "loss can **never** be negative, whatever the inputs."

We write these tests **before** fixing anything, and they must **fail** on today's code. That proves the bugs are real.

> **Analogy:** instead of testing one car on one road, you test it on 500 random roads. If any road breaks it, you've found a real weakness.

**Rules we'll test**

| Rule | Bug it catches |
|---|---|
| Loss is never negative | R03 |
| Impact = 0 never crashes; loss = 0 | R02 |
| Listing a CVE twice gives the same result as once | R01 |
| Portfolio P95 is computed from the summed yearly losses | R08 |
| The asset curve matches its mean, P50 and P95 | R06 |

**Steps (Claude)**
1. Add `hypothesis` to `requirements-dev.txt`.
2. Write `tests/test_risk_properties.py`.
3. Run it and **record the failures** (that's the evidence that the bugs exist).
4. Mark the failing tests as "expected to fail" (`xfail`) so the suite still runs. Each fix in S1-T5 to S1-T7 removes the marks of the bugs it fixes.

**Your check**
```sh
.venv/bin/python -m pytest -v tests/test_risk_properties.py   # expect: 5 passed, 12 xfailed
.venv/bin/python -m pytest                                    # expect: 27 passed, 12 xfailed
```
Expected: the 12 bug tests (names starting `test_r01` … `test_r08`) show as **XFAIL** (expected failure). The 5 other rules already hold today and show **PASSED**. That's correct at this point.

Optional, slower: `HYPOTHESIS_PROFILE=thorough .venv/bin/python -m pytest tests/test_risk_properties.py` tries 1,000 random inputs per rule instead of 100.

The marks are **strict**: when a later task fixes a bug, its test shows `XPASS(strict)` and fails the run until the mark is removed. So a fixed bug can't stay hidden behind its mark.

**Understand it**
- Why do we want a test to fail **before** we fix the bug?

**Evidence:** `docs/evidence/S1/S1-T4-property-tests.md`, with the failure messages copied in.

---

## S1-T5 · Safe loss distributions (fixes R02, R03)

**What and why.** The **PERT distribution** turns a range like "₹10k at least, ₹50k likely, ₹2L at most" into random but realistic loss amounts. Today:
- if all three values are 0, it **divides by zero** and crashes;
- negative values slip through and create **negative losses**.

**The fix**
- low = likely = high → always return that exact value (including 0)
- negative, NaN (not a number) or infinite values → rejected with a clear error
- the values must satisfy `low ≤ likely ≤ high`

**Your check**
```sh
.venv/bin/python -m pytest -v -k "r02 or r03"     # expect: 7 passed
.venv/bin/python -m pytest                        # expect: 34 passed, 5 xfailed
```
Expected: the R02 and R03 tests **PASS**, and their `xfail` marks are removed. (Don't use `-k pert`: it also matches "pro**pert**ies" and selects the whole file.)

**Understand it**
- Why is rejecting bad input better than quietly "fixing" it?

**Evidence:** `docs/evidence/S1/S1-T5-distributions.md`

---

## S1-T6 · Remove duplicate CVEs (fixes R01)

**What and why.** If one asset lists `CVE-2021-44228` twice, the code counts it twice, and the probability jumps from 0.20 to 0.36. One hole is one hole.

**The fix:** each CVE is counted once, and the list is **sorted**, so neither duplicates nor the order of the list can change the result (`asset_cves` in `app/db/models.py`).

**Your check**
```sh
.venv/bin/python -m pytest -v -k r01        # expect: 2 passed (listed twice; different order)
```
Expected: the duplicate test **PASSES** (the same result with 1 or 2 copies).

**Understand it**
- Where else could duplicates sneak in later? (Hint: CSV import in Stage 2.)

**Evidence:** `docs/evidence/S1/S1-T6-dedupe.md`

---

## S1-T7 · Correct portfolio P95 and loss curves (fixes R06, R08)

**What and why.**
- **P95** means "in 95 out of 100 simulated years, the loss is below this number."
- Today the portfolio P95 is computed by **adding each asset's P95**. That's mathematically wrong, because the bad years of different assets don't all happen at the same time.
- **Correct way:** for each of the 10,000 simulated years, add the losses of all assets in **that year**, then take the P95 of those 10,000 totals.
- Also, today the loss numbers move but the curve charts don't (R06). Every number must come from the **same** set of simulated years.

> **Analogy:** for a class's "bad day" score, you don't add each student's worst day ever. You add everyone's scores **on the same day**, then look at the class's bad days.

**Your check**
```sh
.venv/bin/python -m pytest -v -k "portfolio or curve"    # expect: 6 passed
.venv/bin/python -m pytest                                # expect: 39 passed, no xfail left
```
Expected: the counterexample test (every asset's own P95 is 0, but the company has a loss in 26–45% of years, so its P95 must be above 0) **PASSES**, and so does the curve test after strong demo drift.

**Understand it**
- In your own words, why can't P95 values simply be added?
- (Interview question!) When **is** adding valid? Answer: for the **mean**.

**Evidence:** `docs/evidence/S1/S1-T7-portfolio.md`, with before and after numbers for the 11 Evergreen assets and an explanation.

---

## S1-T8 · Version-aware CVSS parser (fixes R04)

**What and why.** **CVSS** is a 0–10 danger score from NVD. It comes in versions (v2, v3.0, v3.1 and now **v4.0**). Today, if a CVE has **only** a v4 score, the code reads it as **0** ("harmless"), which is the worst possible mistake.

**The fix**
- Read the newest available version: v4.0, then v3.1, then v3.0, then v2.
- Store the **version** next to the score.
- If there's no score, store **`null`** (unknown), **never 0**.

**Your check**
```sh
.venv/bin/python -m pytest -v -k cvss            # expect: 9 passed
.venv/bin/python -m pytest                        # expect: 48 passed
.venv/bin/python run.py                           # run once: database goes to revision 0002 → Ctrl + C
.venv/bin/python -m alembic current               # expect: 0002 (head)
```
Expected: the v4-only, v3.1, v2-only, no-score and not-found sample files all parse correctly (files in `tests/fixtures/nvd/`).

**Choice to review in T13:** when NVD lists several scores for one version, CRQ uses NVD's own ("Primary") score. Example: CVE-2023-4966 (Citrix Bleed) is 9.4 from Citrix but 7.5 from NVD, so CRQ now shows 7.5 (the old code took whichever came first). Some tools take the highest score instead, to be cautious.

**Understand it**
- Why is "unknown" safer than "0" here? (Remember the honesty rules in `PRODUCT_PLAN.md`.)

**Evidence:** `docs/evidence/S1/S1-T8-cvss.md`

---

## S1-T9 · Honest feed freshness (fixes R05, R10)

**What and why.** When a download (EPSS, KEV, NVD) **fails**, the app still updates its "last updated" time, so stale data **looks fresh**. Also, the live dashboard changes `last_poll` even when nothing was downloaded.

**The fix:** store these separately, for each source:

| Field | Meaning |
|---|---|
| `attempted_at` | When we last **tried** |
| `last_success_at` | When we last **succeeded**: this is the real data date |
| `status` | `ok` / `partial` (NVD answered for only some CVEs) / `failed`; no row yet = `never` |
| `error` | Why it failed |

The dashboard shows "**EPSS data from 3 days ago (last refresh failed)**" instead of pretending.

**Your check**
```sh
.venv/bin/python -m pytest -v -k freshness     # expect: 5 passed
.venv/bin/python -m pytest                     # expect: 53 passed
.venv/bin/python run.py                        # "Threat data" strip shows e.g. "EPSS data from 1 min ago", "KEV …", "NVD …" → Ctrl + C
```
Expected: the offline-failure test keeps the **old** success time. Your database moves to revision 0003 (new `feed_status` table) on the first run.

**Evidence:** `docs/evidence/S1/S1-T9-freshness.md`

---

## S1-T10 · Stable WebSocket (fixes R09, R11)

**What and why.** The **WebSocket** is a permanently open line between the browser and the server, used for live updates. Two bugs:
- if a new browser connects **while** an update is being sent, Python crashes with "Set changed size during iteration" (R09);
- if the very first message to a browser fails, that browser stays in the list forever (R11).

**The fix**
- Send to a **copy** of the browser list, so changes during sending are safe.
- Always remove a browser from the list when anything goes wrong (`try/finally`).
- Add a **timeout**, so one slow browser can't block everyone.

> **Analogy:** a teacher reading out a class list while new students walk in. Read from a **photocopy** of the list, not the one being written on.

**Your check**
```sh
.venv/bin/python -m pytest -v -k websocket     # expect: 6 passed
.venv/bin/python -m pytest                     # expect: 59 passed
```
Expected: the connect-during-broadcast and failed-first-send tests **PASS**, along with the slow-browser, unexpected-error, failed-send and normal-disconnect tests.

**Evidence:** `docs/evidence/S1/S1-T10-websocket.md`

---

## S1-T11 · Honest health check

**What and why.** `/health` always says `ok: true`, even when all the feeds are failing. Monitoring tools would believe everything is fine.

**The fix: three separate answers**

| Endpoint | Question it answers |
|---|---|
| `/health/live` | Is the program running? |
| `/health/ready` | Can it serve users (database OK)? |
| `/health/feeds` | Is the threat data fresh, stale or failed (per source)? |

The old `/health` is kept, but now tells the truth.

**Your check**
```sh
.venv/bin/python run.py
# in a second Terminal window:
curl -s http://127.0.0.1:8002/health/live
curl -s http://127.0.0.1:8002/health/ready
curl -s http://127.0.0.1:8002/health/feeds
```
Expected: three sensible JSON answers. With Wi-Fi off at startup, `/health/feeds` shows failed or stale, **not ok**, and `/health` shows `"ok": false`. (Tests: `.venv/bin/python -m pytest -v -k health` → 9 passed; full suite 68 passed.)

What each status means: `ok` = last download worked and is under 48 h old · `stale` = worked, but more than 48 h ago · `partial` = NVD answered for only some CVEs · `failed` = the last try failed · `never` = never tried. `/health/ready` answers **HTTP 503** when the database is missing or not fully migrated.

**Evidence:** `docs/evidence/S1/S1-T11-health.md`

---

## S1-T12 · Works without internet (local CSS and JS)

**What and why.** The dashboard downloads **Tailwind CSS** and **Chart.js** from the internet (CDNs) every time it opens. Without internet the page breaks, and it also tells those CDN companies every time someone opens CRQ.

**The fix**
- Copy **Chart.js** into `app/web/static/vendor/`, with its **MIT license** file (free to use if the license is kept).
- Replace the Tailwind CDN with a small **hand-written CSS** file.
- Remove the flashing "live" animations. A risk tool should look calm and trustworthy.
- **Added at Naman's request:** a proper layout and theme (top bar, threat-data strip, 4 key figures, 2 charts including the company loss curve, a clearer asset table, an alerts panel). Light theme that switches to dark automatically with the Mac's dark mode.

**Your check**
1. Turn **Wi-Fi off**.
2. `.venv/bin/python run.py`, then open http://127.0.0.1:8002
3. Expected: the page and charts load fully and look clean. (The threat-data strip will say the downloads failed, which is honest: there is no internet.)
4. Turn Wi-Fi back on.

**Evidence:** `docs/evidence/S1/S1-T12-offline-ui.md`, with a screenshot.

---

## S1-T13 · Methodology document v2 (you review)

**What and why.** `docs/methodology.md` explains **how CRQ calculates risk**, in plain words. Customers, interviewers and you yourself must be able to understand and trust it.

**Contents**
1. What CRQ estimates (and what it does not)
2. Inputs: assets, loss ranges, CVEs, EPSS, KEV, CVSS
3. Step by step: event rate, PERT loss, Poisson count, 10,000 simulated years
4. Mean, P50, P95 and the loss curve, with a worked example
5. Why P95 values can't be added
6. Limits and assumptions (EPSS is a 30-day probability; independence assumption)
7. What changed from the original demo (R01–R11)

**Your task (important):** read it fully. Mark any sentence you don't understand. Claude rewrites those parts until you can **explain the whole method to a friend in 5 minutes**. This document is also your interview preparation.

**Evidence:** `docs/evidence/S1/S1-T13-methodology.md`, with your review notes.

---

## Gate G1: Stage 1 is complete when ALL are true

```sh
cd ~/Desktop/PROJECT/CRQ
.venv/bin/python -m pytest -v        # all pass, no xfail left
git status                           # clean
```

- [x] All 11 bugs (R01–R11) have a test that passes
- [x] No `xfail` marks remain in the tests
- [x] Demo mode is isolated from real data (S1-T3)
- [x] The dashboard works with Wi-Fi off (S1-T12)
- [x] `docs/methodology.md` is written; CVSS decision made; your line-by-line review continues alongside Stage 2 (S1-T13)
- [x] The app still starts with `.venv/bin/python run.py` on 127.0.0.1:8002
- [x] Everything is committed and pushed to GitHub (private)

When all are ticked, say **"Stage 1 done, please verify"**. Claude re-runs every check, then updates `docs/STAGE2_GUIDE.md`.

**✅ Gate G1 passed on 25 Nov 2026:** 73 tests pass, no xfail, R01–R11 each have a test. Next: `docs/STAGE2_GUIDE.md`.

## What you can say in interviews after Stage 1

- "I refactored a 491-line monolith into a modular FastAPI package without changing behaviour, verified by tests and an API comparison."
- "I used property-based testing (Hypothesis) to expose 5 maths bugs before fixing them."
- "I corrected the portfolio tail-risk aggregation: P95 must come from the summed simulated years, not from adding per-asset P95s."
- "I made the system honest about uncertainty: unknown CVSS is null, not 0, and stale data is shown as stale."
