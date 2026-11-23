# S1-T7 evidence: correct portfolio P95 and curves (fixes R08, R06)

**Date:** 23 November 2026 · **Branch:** `s1-t7-portfolio` · **PR:** #8

## What changed

| File | Change |
|---|---|
| `app/risk/engine.py` | `quantify_risk` split into steps: `simulate_annual_losses` (10,000 simulated years), `summarize_losses` (ALE, P50, P95, curve from the same years), and new `portfolio_summary` (adds every asset's loss inside each simulated year, then summarises). Numbers unchanged. |
| `app/services/assessment.py` | `aggregate_p95` (and new `aggregate_p50`, `portfolio_curve`) come from `portfolio_summary`. Each asset's years are re-simulated from its inputs; fixed seeds make them exactly the years behind its stored numbers. `aggregate_ale` stays the sum of asset ALEs. |
| `app/demo/simulation.py`, `app/state.py` | Drift scales the curve by the same ratio as ALE/P50/P95. The overlay records the risk multiplier and the drift scale so the company totals include demo changes. |
| `tests/test_risk_properties.py` | Last 2 xfail marks (R06, R08) removed; header updated |
| `ARCHITECTURE.md`, `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` | Company totals and drift documented; S1-T7 marked done |

## Checks

| Check | Result |
|---|---|
| Full suite | **39 passed, no xfail left** (was 36 passed, 3 xfailed) |
| Thorough profile (1,000 inputs per rule) | 17 passed |
| Engine split: 66 risk results before and after | Fingerprint `be3755f0732a955d`, identical |
| R08 counterexample (10 / 20 assets, each with its own P95 = 0) | Company P95 now above 0 (was 0) |
| Old vs new demo, 141 frames (backup copy, internet blocked) | All asset numbers, alerts and order **identical**; only curves after drift and company P50/P95 differ, as intended. Curve-vs-numbers mismatches: old 0, new 0 frames (normal drift steps are small; the R06 test forces a strong one) |
| **Demo company P95** | Old (sum of asset P95s): **$42,917,628**. Correct (summed years): **$31,180,062**. Adding P95s overstated the bad year by 38% here, and understated it (to 0) in the R08 counterexample: it can be wrong either way |
| Speed | `dashboard_payload` 6.2 ms per call for 11 assets (re-simulates each asset). Storing the years is planned for Stage 4 |

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| NumPy (`np.sum(axis=0)`, `np.percentile`) | Maths library; `axis=0` adds arrays position by position, i.e. year by year | Portfolio totals per simulated year; percentiles |
| pytest + Hypothesis | Testing tools | R06 and R08 rules, now passing; thorough profile |
| Scratch scripts (snapshot, old-vs-new frames, timing) | Small Python scripts outside the project | Proved unchanged numbers, intended differences only, and speed |
| git archive | Exports a clean copy of a branch | Old code for the frame comparison |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #8, check, merge |
