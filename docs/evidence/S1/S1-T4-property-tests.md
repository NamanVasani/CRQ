# S1-T4 evidence: property tests that expose the maths bugs

**Date:** 23 November 2026 · **Branch:** `s1-t4-property-tests` · **PR:** #5

## What was added

| File | Change |
|---|---|
| `tests/test_risk_properties.py` | 17 property tests (Hypothesis): 5 rules that hold today, 12 that known bugs break |
| `tests/conftest.py` | Shared `stored_db` setup moved here from `test_demo_isolation.py` (no behaviour change); Hypothesis settings: `crq` profile (100 inputs per rule, no time limit) and `thorough` (1,000) |
| `requirements-dev.txt` | `hypothesis>=6,<7` (installed: 6.170.17, with `sortedcontainers` 2.4.0). Developer-only; the runtime lock file is unchanged |
| `pytest.ini`, `.gitignore` | Skip and ignore Hypothesis's `.hypothesis/` folder |
| `ARCHITECTURE.md`, `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` | Tests described; S1-T4 marked done |

No application code changed in this task.

## The rules

| Rule | Bug | Today | Fixed in |
|---|---|---|---|
| Valid inputs never give a negative or non-finite loss | (guard) | PASSED | — |
| PERT samples stay inside low…high | (guard) | PASSED | — |
| Fresh results: each asset's P50, P95 and ALE agree with its own curve | (guard; proves the R06 rule is right) | PASSED | — |
| Portfolio ALE = sum of asset ALEs (averages add up) | (guard) | PASSED ×2 | — |
| Listing a CVE twice gives the same result as once | R01 | XFAIL | S1-T6 |
| CVE order does not change the result | R01 | XFAIL | S1-T6 |
| Business impact 0 gives loss 0 (no crash) | R02 | XFAIL | S1-T5 |
| PERT with low = likely = high returns that value | R02 | XFAIL | S1-T5 |
| A negative business impact is rejected (ValueError) | R03 | XFAIL | S1-T5 |
| NaN / +∞ / −∞ business impact is rejected | R03 | XFAIL ×3 | S1-T5 |
| PERT rejects negative or unordered values | R03 | XFAIL | S1-T5 |
| After demo drift, P50/P95/ALE still agree with the curve | R06 | XFAIL | S1-T7 |
| Portfolio P95 comes from summed yearly losses | R08 | XFAIL ×2 | S1-T7 |

Every bug rule has a fixed `@example` (or fixed parameters) that shows the bug, so it fails on
every run and does not depend on Hypothesis finding a bad input by chance.

## Failures recorded before the xfail marks were added

Run: `pytest tests/test_risk_properties.py` with no marks → **12 failed, 5 passed**.
Each failure was read to confirm it shows the real bug, not a mistake in the test.

**R01, duplicate CVE.** One CVE (EPSS 0.5) listed in two software entries:
```
{'vulnerability': 0.75} != {'vulnerability': 0.5}
{'lef': 1.35} != {'lef': 0.9}
{'p50': 1127114.53} != {'p50': 792740.64}
```
The model treats one weakness as two independent chances (1 − 0.5 × 0.5 = 0.75).

**R01, order.** The same two CVEs, listed in reverse order:
```
{'ale': 1163561.81} != {'ale': 1180168.92}
{'p50': 981434.46} != {'p50': 995845.07}
```
The random seed is built from the CVE list in its given order, so order changes the numbers.

**R02, zero impact.** `quantify_risk` with business impact 0, and `pert(0, 0, 0)`:
```
ZeroDivisionError: float division by zero
```

**R03, bad amounts.** Business impact −100,000, NaN, +∞ and −∞; `pert(-10, 5, 20)`:
```
Failed: DID NOT RAISE <class 'ValueError'>      (all five cases)
```
They are accepted silently and produce negative or broken losses.

**R06, curves.** One strong demo drift step (assets.json, EPSS 0.20, CVSS 7.5):
```
common = -100000:
  EIS-MFT-01: P95 17638.1 does not match its curve
  EIS-WEB-01: P95 12853.71 does not match its curve
  EIS-VPN-01: P95 10659.85 does not match its curve
  EIS-MAIL-01: P95 6045.26 does not match its curve
common = +100000: no mismatch with this data (the scaled values stay between curve points)
```
Drift scales P50/P95 but leaves the curve unchanged. Both directions are checked on every run.

**R08, portfolio P95.** 10 or 20 independent assets, each with about a 3% chance of loss per
year (each asset's own P95 is 0). The company has a loss in about 26% (10 assets) or 45%
(20 assets) of years, so its P95 must be above 0:
```
assert 0.0 > 0          (both cases)
```
Adding asset P95s gives 0, which says "95% of years have no loss" when only 55–74% do.

## Checks after the marks were added

| Check | Result |
|---|---|
| `pytest tests/test_risk_properties.py -v` | **5 passed, 12 xfailed** |
| Full suite, 4 runs in a row | **27 passed, 12 xfailed** each time, no warnings |
| `thorough` profile (1,000 inputs per rule), seeds 1–4 | 5 passed, 12 xfailed each time; `--hypothesis-show-statistics` confirms 1,000 examples ran |
| Strict marks work | On a scratch copy, a pretend PERT fix made the R02 test report `XPASS(strict)` → **1 failed**, naming the bug and task. The scratch copy was deleted |
| Real `evergreen.db` | Not used by any test |

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| **Hypothesis** *(new)* | Free property-testing library: it generates many random inputs to check a rule, and when a rule breaks it shrinks the input to the simplest failing case | All 17 rules; `@given` makes the random inputs, `@example` pins a known failing case, `st.composite` builds random valid assets |
| pytest `xfail(strict=True)` | Marks a test as expected to fail; strict turns an unexpected pass into a failure | Keeps the suite green while the 12 bug tests stay visible, and forces each mark's removal when its bug is fixed |
| pytest `parametrize`, fixtures, `conftest.py` | Run one test with several inputs; shared setup; the file where shared setup lives | NaN/∞ cases, 10/20-asset portfolios, temporary databases |
| NumPy | Maths library used by the risk engine | PERT sampling checks |
| SQLAlchemy + Alembic (`run_migrations`) | Database library and migrations | Building the temporary portfolio databases |
| pip | Python package installer | Installed Hypothesis into `.venv` |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #5, review, merge |
