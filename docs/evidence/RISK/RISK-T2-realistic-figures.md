# RISK-T2: realistic ₹ risk figures (λ rule v2 + turnover cap)

**Date:** 4 December 2026 · **Branch:** `risk-t2-realistic-figures` · **Maths changed:** yes (λ rule `lambda-v2`,
engine `crq-engine-v3`, planner `planner-v2`) · **Stored customer data changed:** no · **Migration:** none needed

## What the task was (plain words)

CRQ said the demo company (org 1) could expect to lose about **₹193 crore a year** to software weaknesses.
RISK-T1 found why: (1) one rule let an asset be "fully breached" 4 or 5 times every year, and (2) several loss
ranges were huge (old US$ figures converted to ₹). Naman approved two fixes:

1. **Frequency rule v2 (options B + D):** each product on an asset counts once, and an asset is broken into
   **at most once a year**, with chance 1 − e^(−λ) (never above 1).
2. **Use the turnover when known:** loss sizes in the My Business wizard follow the turnover; any one incident is
   **capped at 50% of turnover** while calculating, with a note on the asset; without a turnover, assets with a
   high loss above **₹10 crore** get a "This looks very large — please check" flag.

Customer data is never rewritten: the cap is applied only at calculation time.

## What was done

| Part | Change | Where |
|---|---|---|
| λ rule v2 | `annual_probability(λ) = 1 − e^(−λ)`; every λ sentence ends "chance of a successful break-in this year = …% (at most once a year)"; version `lambda-v2` | `app/risk/lambda_rule.py`, `docs/lambda_rule.md` |
| Simulation | a year's loss = (break-in yes/no with that chance) × one incident, instead of Poisson count × incident; optional `loss_cap` cuts each incident; the cap is not part of the random seed, so it can only lower a year's loss | `app/risk/engine.py` |
| Everywhere the engine is used | stored numbers (`recalculate_risk`), Dashboard, saved checks (snapshots record the band in `inputs.profile`), budget planner (break-in when u > e^(−λ)), explain panel (hand check = chance × average cost) | `app/services/assessment.py`, `app/risk/snapshot.py`, `app/risk/planner.py`, `app/risk/explain.py` |
| Turnover cap + notes | `loss_cap(band)` = 50% of the band's turnover; `loss_note()` = "Capped at X based on your turnover …" or "This looks very large — please check" | `app/customer/profile.py` |
| Wizard sizes | Small 0.5% / Medium 2% / Large 5% of turnover when the band is known (range ¼×–3×); the size words change as soon as the owner picks a band | `app/customer/business.py`, `app/web/static/js/customer.js` |
| Notes on screen | My Business list shows the note under the asset's size; the expert explain panel lists it | `app/inventory/editing.py`, `app/risk/explain.py` |
| Changing the band | recalculates the numbers at once | `app/api/customer.py` |

### Chosen values

| Value | Chosen | Why |
|---|---|---|
| Small / Medium / Large (band known) | 0.5% / 2% / 5% of the band's turnover | the owner's suggestion; Large × 3 = 15% of turnover stays below the cap |
| Range | ¼× to 3× (unchanged) | same shape as before |
| Cap per incident (band known) | **50% of the band's turnover** (₹12.5 lakh … ₹37.5 crore) | more than half a year's turnover would close most SMEs |
| Sanity flag (no band) | high loss above **₹10 crore** | far above any preset (Large high = ₹75 lakh) |
| Scenarios (phishing, ransomware …) | still Poisson, not capped | they are company-wide, not one asset; not part of this approval |

### Product counted once: an honest note

"Combine each product's CVEs as 1 − Π(1 − p), then combine products the same way" gives **exactly the same
number** as v1's single 1 − Π over the asset's distinct CVEs (multiplying the "no success" chances in groups
or all at once is the same product). v1 already never summed CVEs, so part B changes no number; it is written
down as the rule. **The drop comes from part D** (at most one break-in a year) and from the cap.

## Before and after: org 1 on a copy of `evergreen.db`

The live database was only read (SQLite backup API into a scratch copy). Numbers: expected loss a year per
asset (10,000 simulated years); "flag" = please-check note, "capped" = turnover note.

| Asset | λ | Before (v1) | After, no band | After, band ₹5–50 crore (cap ₹10 crore) | After, band ₹1.5–5 crore (cap ₹1.5 crore) |
|---|---|---|---|---|---|
| Partner File Exchange | 4.275 | ₹71.56 cr | ₹16.54 cr · flag | ₹9.77 cr · capped | ₹1.48 cr · capped |
| Logistics Customer Portal | 4.275 | ₹52.13 cr | ₹12.03 cr · flag | ₹9.33 cr · capped | ₹1.48 cr · capped |
| Remote Access Gateway | 4.275 | ₹41.65 cr | ₹9.56 cr · flag | ₹8.59 cr · capped | ₹1.48 cr · capped |
| Corporate Email | 2.138 | ₹14.93 cr | ₹6.24 cr | ₹6.17 cr | ₹1.33 cr · capped |
| Engineering Knowledge Base | 1.425 | ₹6.87 cr | ₹3.68 cr | ₹3.68 cr | ₹1.14 cr · capped |
| Shipment Production Database | 0.277 | ₹5.47 cr | ₹4.69 cr · flag | ₹2.36 cr · capped | ₹0.36 cr · capped |
| Billing Payment Gateway | 0.018 | ₹0.22 cr | ₹0.21 cr · flag | ₹0.16 cr · capped | ₹0.03 cr · capped |
| Employee Laptop Fleet | 0.006 | ₹0.04 cr | ₹0.04 cr | ₹0.04 cr | ₹0.01 cr · capped |
| Customer Document Archive | 0.006 | ₹0.04 cr | ₹0.04 cr · flag | ₹0.04 cr · capped | ₹0.01 cr · capped |
| Sales CRM | 0.003 | ₹0.00 cr | ₹0.01 cr | ₹0.01 cr | ₹0.01 cr · capped |
| Legacy Finance File Server | 0.002 | ₹0.01 cr | ₹0.01 cr | ₹0.01 cr | ₹0.00 cr · capped |
| **Software weaknesses** | | **₹192.92 cr** | **₹53.03 cr** | **₹40.15 cr** | **₹7.31 cr** |
| Other risks (scenarios) | | ₹0.06 cr | ₹0.06 cr | ₹0.06 cr | ₹0.06 cr |
| **Expected loss a year** | | **₹192.98 cr** (High) | **₹53.09 cr** (High) | **₹40.21 cr** (High, ≈ 201% of ₹20 crore) | **₹7.37 cr** (High, ≈ 246% of ₹3 crore) |

(The band was set on the scratch copy only. Tiny differences between the "no band" and "band" columns on
uncapped assets are simulation wobble, within the ± error.)

**What is still big, and why.** Even after v2, org 1 is "High": five assets have a break-in chance of 76–99% a
year (many KEV CVEs, EPSS ≈ 1) and the loss ranges are still the migrated ₹ crore figures. Seven assets carry
the please-check flag for exactly that reason. **Option A of RISK-T1 (re-entering realistic loss ranges, or
adding the turnover band) is the remaining step, and it is Naman's data to decide.**

## Tests

| Test | What it proves |
|---|---|
| `tests/test_risk_t2.py` (new, 15 tests, 6 with Hypothesis) | yearly chance always between 0 and 1; one more CVE never lowers it; controls never raise it; at most one incident a simulated year; **no simulated year ever passes the cap** (random ranges and caps); the cap never raises a year's loss; bad caps refused; snapshot and planner use the same cap; band sizes; on a seeded database the cap applies at calculation time and the stored amounts are byte-for-byte unchanged; wizard sizes per organisation |
| `tests/test_lambda.py`, `tests/test_snapshots.py` | version names `lambda-v2` / `crq-engine-v3`; λ sentence now states the yearly chance |
| `tests/test_loss_figure.py` | wiki by hand: v1 ₹6,89,76,362 kept as the record; v2 = (1 − e^−1.425) × ₹4,84,04,464 = **₹3,67,62,781** |
| `tests/test_convergence.py` | reference case by hand: (1 − e^−3.6) × ₹10,05,208 = **₹9,77,742** (was 3.6 × = ₹36,18,750) |
| `tests/test_browser.py` | the wizard shows "Large: about ₹15 lakh" after choosing ₹1.5–5 crore, and saves it |

No property test was weakened: "λ never passes its ceiling" and "ALE scales exactly with the loss range" still pass unchanged.

## Tools used (explained simply)

- **Python + NumPy**: the simulation plays 10,000 imaginary years; NumPy does that quickly with arrays of numbers.
- **pytest**: runs every test file and says pass or fail. **Hypothesis**: invents hundreds of random inputs
  (CVE lists, loss ranges, caps) to try to break a rule such as "never above the cap".
- **Playwright**: drives a real (headless) browser through the My Business wizard, like a person clicking.
- **ruff**: checks the Python code style. **GitHub Actions**: runs all checks again on GitHub for the pull request.
- **SQLite backup API**: made a read-only copy of the live database so the before/after numbers never touched it.
