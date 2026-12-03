# RISK-T3: company-wide cap, scenarios once a year, realistic sample company

**Date:** 4 December 2026 · **Branch:** `risk-t3-company-cap` · **Maths changed:** yes (`scenarios-v2`, `planner-v3`)
· **Stored customer data changed:** no · **Migration:** none · **Live database:** only read (backup API into a scratch copy)

## What the task was (plain words)

After RISK-T2 the sample company still showed about ₹53 crore a year. Naman approved three more fixes:

1. **A company-wide cap.** When CRQ knows the turnover band, everything the business could lose in one simulated
   year (all its systems + phishing, ransomware and the other risks) is counted as at most **one year's turnover**.
   Without a band: no cap, the "please check" flags stay, and the Dashboard asks the owner to add the turnover.
2. **Realistic sample company.** A script (opt-in, dry run by default) gives org 1 the wizard's Small / Medium /
   Large sizes and a ₹5-50 crore turnover band. It was run only on a copy.
3. **Scenarios like assets.** Phishing, ransomware, etc. now happen at most once a year (chance 1 − e^(−λ)) and one
   incident is cut at the same 50% turnover cap as an asset.

## What was done

| Part | Change | Where |
|---|---|---|
| Company cap | `company_cap(band)` = **100%** of the band's turnover; `company_summary()` adds assets + scenarios inside each simulated year, cuts each year at the cap, and gives average, P25, P50, P75, P95 and the share of years cut | `app/customer/profile.py`, `app/risk/engine.py` |
| Everywhere | Dashboard (`company_total`), saved checks (`total` gets `company_cap`, `capped_share`, `uncapped_ale` when a band is known), budget planner (`planner-v3`) | `app/services/assessment.py`, `app/risk/snapshot.py`, `app/risk/planner.py` |
| Scenarios | at most once a year, `probability` = 1 − e^(−λ) shown per scenario; per-incident cap; explain panel hand check = chance × average | `app/risk/scenarios.py` (`scenarios-v2`), `app/risk/explain.py`, `app/api/risk.py` |
| Dashboard words | "Most years: ₹X to ₹Y" (P25-P75), "A bad year (1 in 20): ₹Z" (P95), a plain note when the cap bites, and "Add your turnover →" when no band | `app/customer/summary.py`, `app/web/static/js/customer.js`, `app/web/index.html` |
| Sample company | `scripts/reset_demo_losses.py`: dry run default; `--apply` writes `<db>.before-reset-<time>` first (SQLite backup API), then one transaction; a second run says "nothing to change" | `scripts/reset_demo_losses.py` |

### Chosen values

| Value | Chosen | Why |
|---|---|---|
| Company cap | **100% of the band's turnover per simulated year** | a business cannot lose more than a year's turnover in a year; above that it has closed. The expected loss is the average of 10,000 years, so it stays well below: the cap trims only the worst years |
| Per-incident cap (assets and now scenarios) | 50% of turnover (unchanged from RISK-T2) | one incident costing more than half a year's turnover would close most SMEs |
| Likely range | P25 to P75 of the yearly company totals | half of the simulated years land inside; simple to say |
| Bad year | P95 | "about 1 year in 20 is worse" |
| Sample company sizes | critical → Large (5%), high → Medium (2%), others → Small (0.5%) of turnover; range ¼× to 3× | same presets as the My Business wizard |
| Sample company band | ₹5-50 crore (counted as ₹20 crore) | matches a mid-size logistics/IT firm like the demo |

## Before and after: org 1 on a copy of `evergreen.db`

| | Before (now, no band) | Band ₹5-50 crore only | After the script (band + Small/Medium/Large) |
|---|---|---|---|
| Software weaknesses | ₹53.03 crore | ₹40.15 crore (per-incident cap) | ₹8.14 crore |
| Other risks (scenarios) | ₹0.05 crore | ₹0.05 crore | ₹0.05 crore |
| **Expected loss a year** | **₹53.08 crore** | **₹20.0 crore** (company cap bites in 99.9% of years) | **₹8.19 crore** |
| Most years (P25-P75) | ₹44.7-59.9 crore | about ₹20 crore | ₹7.1-9.2 crore |
| Bad year (1 in 20) | ₹76.7 crore | ₹20 crore (the cap) | ₹11 crore |
| Level | High (no turnover) | High | High (≈ 4.1% of ₹20 crore) |

After the script, per system (expected loss a year): Logistics Customer Portal ₹2.09 cr, Partner File Exchange
₹2.07 cr, Remote Access Gateway ₹2.07 cr, Corporate Email ₹0.74 cr, Engineering Knowledge Base ₹0.64 cr, Shipment
Production Database ₹0.48 cr, Billing Payment Gateway ₹0.03 cr, the other four below ₹0.01 crore. The company cap
does not bite (0% of years), so the expected loss is far below the ₹20 crore cap, as intended.

**Why still High.** Three internet-facing critical systems carry KEV weaknesses with EPSS ≈ 1, so each is broken into
in about 99% of simulated years, each time costing around ₹1 crore. That is an honest result for unpatched,
actively-exploited software. Patching them (Action Plan) is what moves the level, not the cap.

The script's dry run on the copy (first lines):

```
turnover band: not set -> 5cr_50cr
  Shipment Production Database (critical): ₹2.57 crore / ₹10.27 crore / ₹25.67 crore -> ₹25.0 lakh / ₹1.00 crore / ₹3.00 crore
  Employee Laptop Fleet (high): ₹98.0 lakh / ₹3.92 crore / ₹9.80 crore -> ₹10.0 lakh / ₹40.0 lakh / ₹1.20 crore
  Sales CRM (medium): ₹32.7 lakh / ₹1.31 crore / ₹3.27 crore -> ₹2.5 lakh / ₹10.0 lakh / ₹30.0 lakh
  ...
```

**For Naman:** the script was NOT run on the live database. To use it: stop CRQ, run
`python scripts/reset_demo_losses.py --db evergreen.db` (look), then add `--apply`, then start CRQ again.

## Tests

| Test | What it proves |
|---|---|
| `tests/test_risk_t3.py` (new, 14 tests, 4 with Hypothesis) | the company cap is never exceeded and only lowers years; it is monotonic (a bigger cap never lowers the average); yearly chance is between 0 and 1 and grows with λ; a scenario year never exceeds one incident or the per-incident cap; snapshot and planner never pass the company cap; Dashboard nudge without a band and cap with one; the script's dry run changes nothing, `--apply` makes exactly one backup equal to the old data, a second run changes nothing; its sizes equal the wizard's |
| `tests/test_scenarios.py`, `tests/test_convergence.py` | hand checks: phishing (1 − e^−0.6) × ₹3,08,333 = **₹1,39,116** (v1 λ × average was ₹1,85,000) |
| `tests/test_sensitivity.py` | the training control's "if missing" bar follows (1 − e^−λ) instead of a straight × 1/0.7 |
| `tests/test_snapshots.py` | model version now says `scenarios-v2` |

## Tools used (explained simply)

- **Python + NumPy**: plays 10,000 imaginary years and adds every loss inside each year before capping it.
- **sqlite3 (built into Python)**: the script changes the database file directly, and its backup API makes a
  full safe copy first. It was also used to copy the live database read-only for the numbers above.
- **pytest + Hypothesis**: Hypothesis invents hundreds of random yearly losses and caps to try to break the rules
  "never above the cap" and "a bigger cap never gives a smaller answer".
- **ruff** (style check) and **GitHub Actions** (runs every check again on GitHub).
