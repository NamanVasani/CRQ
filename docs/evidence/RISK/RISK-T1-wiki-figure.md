# RISK-T1: why the internal wiki shows ₹6.9 crore a year

**Date:** 2 December 2026 · **Branch:** `fix-loss-figure` · **Maths changed:** no · **Frozen snapshots changed:** no

> **Status (4 December 2026): resolved in [RISK-T2](RISK-T2-realistic-figures.md).** Naman chose **B + D** as
> λ rule v2 (each product counted once; at most one break-in per asset per year, chance 1 − e^−λ) plus a
> **turnover cap** (one incident ≤ 50% of turnover when the band is known; "please check" above ₹10 crore when
> not). The wiki now shows ≈ ₹3.7 crore a year instead of ₹6.9 crore; org 1 in total ≈ ₹53 crore (no band)
> instead of ₹193 crore. Option A (re-entering the migrated loss ranges) is still Naman's to do.

The AI explainer said the asset **Engineering Knowledge Base** (EIS-WIKI-01, Confluence 8.4.1, internal only)
has an expected loss of **₹6,92,25,695 per year**. That looks far too big for one internal wiki, so we traced
every step on a **copy** of the real database (the real `evergreen.db` was only read, never written).

## Verdict

**Not a bug.** The code does exactly what the methodology says. The figure is big because of two things that
are **choices**, not mistakes:

1. **The loss range typed in for the wiki is large** (most likely **₹2.43 crore per incident**).
2. **The λ rule hits its ceiling**: it expects **1.4 successful attacks every year** on this wiki.

₹2.43 crore × about 1.6 (bad-case spread, follow-on costs, severity) ≈ ₹4.84 crore per incident, × 1.425 incidents a year ≈ **₹6.9 crore**.

## Step by step (checked by hand, and pinned in `tests/test_loss_figure.py`)

| Step | Value | Where it comes from |
|---|---|---|
| Loss range (low / likely / high) | ₹60,67,750 / ₹2,42,71,000 / ₹6,06,77,500 | Migration 0004 converted the old database's **US$65,000 / 2,60,000 / 6,50,000** at ₹93.35 |
| Base rate (high criticality) | 0.6 attempts a year | CRQ default |
| Internet factor | ×1 (internal) | CRQ default |
| KEV factor | ×2.5 | 4 of the 11 CVEs are in CISA KEV (CVE-2023-22515, -22518, -22527, CVE-2026-21589) |
| Success chance | **0.95 (the ceiling)** | 1 − Π(1 − EPSS) over 11 affected CVEs; three have EPSS ≈ 1.0, so the result is 0.9999…, cut to 95% |
| **λ** | **0.6 × 1 × 2.5 × 0.95 = 1.425 a year** | |
| "Possibly affected" weight 0.5 | not used | all 11 counted findings are "affected" |
| Severity scale | 0.75 + 9.8 / 20 = 1.24 | highest CVSS 9.8 |
| One incident (average) | (₹2,73,04,875 primary + ₹1,17,30,983 follow-on) × 1.24 = **₹4,84,04,464** | PERT means |
| **Expected loss a year** | 1.425 × ₹4,84,04,464 = **₹6,89,76,362** | the simulation gives ₹6.87 crore ± its error; the explainer's ₹6.92 crore was computed earlier, before a later refresh |

## Where the big loss range came from

The repo's `assets.json` (used only to seed a **new, empty** installation) has the wiki at ₹2,42,710 most
likely: **exactly 100 times smaller**. The live database never used that file: it was migrated from the original
database, whose dollar figures were 100 times bigger than the repo copy (the S2-T1 evidence records the real
total: **$58,10,000** before, ₹54,23,63,500 after). Both are inputs; neither is computed wrongly. The test
`test_the_same_wiki_with_the_repo_seed_range_is_100_times_smaller` shows the same wiki at the seed range gives ≈ ₹6.9 lakh.

## The other 10 assets (same copy, same code)

| Asset | Tier · internet | Counted CVEs | λ a year | Likely loss / incident | Expected loss a year |
|---|---|---|---|---|---|
| Partner File Exchange | critical · yes | 38 | 4.275 (ceiling) | ₹8.40 cr | **₹71.6 cr** |
| Logistics Customer Portal | critical · yes | 12 | 4.275 (ceiling) | ₹6.07 cr | **₹52.1 cr** |
| Remote Access Gateway | critical · yes | 33 | 4.275 (ceiling) | ₹4.85 cr | **₹40.8 cr** |
| Corporate Email | high · yes | 148 (all "possibly") | 2.138 (ceiling) | ₹3.55 cr | ₹15.2 cr |
| Engineering Knowledge Base | high · no | 11 | 1.425 (ceiling) | ₹2.43 cr | ₹6.9 cr |
| Shipment Production Database | critical · no | 44 | 0.277 | ₹10.27 cr | ₹5.5 cr |
| Billing Payment Gateway | critical · yes | 0 | 0.018 (1% floor) | ₹7.28 cr | ₹0.22 cr |
| Employee Laptop Fleet, Customer Document Archive, Sales CRM, Legacy Finance File Server | — | 0 | 0.002–0.006 | — | under ₹0.05 cr each |

**Five of the 11 assets sit on the λ ceiling.** Their numbers are driven by the ceiling (95% success × KEV ×2.5),
not by how many or which CVEs they have. Corporate Email reaches the ceiling with only "possibly affected"
findings: 148 of them at weight 0.5 still multiply up to 0.9999.

## Why this is a modelling issue (in plain words)

- **EPSS is "will anyone in the world exploit this CVE in the next 30 days"**, not "will an attacker succeed against
  *this* wiki". v1 uses it as a success chance (labelled "heuristic"). For famous CVEs it is ≈ 1.0, so one such CVE
  already means "every attempt succeeds".
- **1 − Π(1 − EPSS) treats every CVE as an independent door.** 11 holes in the same Confluence install are not
  11 independent chances; patching once closes most of them.
- **Poisson λ above 1** means "more than one full breach of the same wiki every year", each costing the whole
  loss range again. Real companies rarely lose the same system twice a year.

## Options for Naman (nothing changed yet; you choose)

| # | Option | Effect on the wiki (rough) | Cost |
|---|---|---|---|
| A | **Keep the maths, fix the inputs.** Re-enter each loss range in today's ₹ (the old $ figures may not fit), and use the existing **λ override** where you know your history (e.g. 0.1 a year) | depends on your numbers | none; no code |
| B | **Count one product once:** use the highest EPSS per software instead of combining all its CVEs | none for the wiki (its top EPSS is already ≈ 1); could lower Corporate Email (148 "possibly" CVEs on one product) | small; λ rule v2 |
| C | **Lower the ceiling** on the success chance (e.g. 50% instead of 95%) | ≈ ₹3.6 cr | one constant; λ rule v2 |
| D | **At most one breach per asset per year** (Bernoulli: chance = 1 − e^−λ instead of Poisson counts) | λ 1.425 → chance 0.76 → ≈ ₹3.7 cr | small; λ rule v2 |
| E | **Internal assets get fewer attempts** (×0.5 when not internet-facing) | ≈ ₹3.4 cr | one constant; λ rule v2 |

Suggestion: **A now** (it is your data), and **B + D together** as λ rule v2 if you want the model itself to be more
conservative. Any of B–E gets a new rule version (`lambda-v2`); frozen assessments keep `lambda-v1` and stay
reproducible, as the snapshot rules require.

## What changed in this PR

| File | Change |
|---|---|
| `tests/test_loss_figure.py` | hand-computed wiki λ and ALE; the 100× seed check; property tests: λ never passes its ceiling however many CVEs, ALE scales exactly with the loss range |
| `docs/methodology.md`, `docs/lambda_rule.md` | the ceiling and the "many CVEs, one product" effect written down as limits |
| this file | the trace and the options |

```
tests/test_loss_figure.py → 5 passed
```
