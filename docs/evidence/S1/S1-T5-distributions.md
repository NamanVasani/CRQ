# S1-T5 evidence: safe loss distributions (fixes R02, R03)

**Date:** 23 November 2026 · **Branch:** `s1-t5-safe-pert` · **PR:** #6

## What changed

| File | Change |
|---|---|
| `app/risk/engine.py` | `pert` rejects non-finite, negative or unordered amounts (`ValueError` with the values); when low = likely = high it returns that exact amount (no division by zero). New `validate_business_impact`: `quantify_risk` rejects a negative, NaN, infinite or non-numeric `business_impact_usd`, naming the asset. |
| `tests/test_risk_properties.py` | The 5 `@xfail_r02` / `@xfail_r03` marks (7 test cases) and their definitions removed |
| `ARCHITECTURE.md`, `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` | PERT rules documented; S1-T5 marked done; the guide's check command corrected (`-k pert` also matched "properties") |

## Checks

| Check | Result |
|---|---|
| Full suite | **34 passed, 5 xfailed** (was 27 passed, 12 xfailed); the 7 R02/R03 cases now pass |
| `pytest -k "r02 or r03"` | 7 passed |
| Thorough profile (1,000 inputs per rule) | 12 passed, 5 xfailed |
| **Normal results unchanged:** 66 risk results (11 assets × 3 intel settings × 2 multipliers) before and after | Fingerprint `be3755f0732a955d` both times, identical |
| Messages | Impact −5000 → `Asset EIS-TEST: business_impact_usd must be a finite amount of 0 or more, got -5000`; impact 0 → ALE 0.0, P95 0.0; `pert(5, 1, 10)` → `PERT amounts must satisfy low <= likely <= high, got (5, 1, 10)` |

Note: if an asset with an invalid impact were ever stored, the refresh stops with that error and
the dashboard shows "degraded" with the message, instead of silently showing impossible numbers.
Checking values when data is imported is planned for Stage 2.

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| Python `math.isfinite` | Checks a number is not NaN or infinity | Input checks in `pert` and the engine |
| NumPy `np.full` | Makes an array filled with one value | Exact constant samples when low = likely = high |
| pytest + Hypothesis | Testing tools (from S1-T4) | The R02/R03 rules, now passing; thorough profile |
| Scratch snapshot script | A small Python script outside the project | Fingerprinted 66 results before and after to prove normal results did not change |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #6, check, merge |
