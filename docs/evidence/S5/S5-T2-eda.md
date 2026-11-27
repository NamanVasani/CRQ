# S5-T2 evidence: 6 questions, each with a chart and a number

**Date:** 28 November 2026 · **Branch:** `s5-t2-eda`
**The evidence itself:** `analytics/01_cve_eda.ipynb` (saved with all its charts and printed numbers).

## What was built

- **`analytics/01_cve_eda.ipynb`**: the notebook. Per question: a short question cell → a code cell that draws **a chart** and prints **the number** → an empty **takeaway** cell for Naman.
- **`analytics/run_notebook.py`**: `python -m analytics.run_notebook analytics/01_cve_eda.ipynb` runs every code cell in order, like Jupyter's *Restart & Run All*, and saves the outputs. It needs no Jupyter server, so it opens no ports. Any error stops the run.
- **Tests:** `tests/test_eda_notebook.py` (5 tests) run the whole notebook on a small made-up dataset and check: it runs top to bottom, all 6 questions have a chart + a number + a takeaway slot, the made-up data has the same columns as the real build, the committed notebook has its outputs, and a broken cell is reported.

## The numbers (real data, built 28 Nov 2026)

| # | Question | Number printed by the notebook |
|---|---|---|
| 1 | CVEs per year | 2025: **48,150** CVEs, **7.4×** the 2015 count (6,494). 2026 so far: 104,978 |
| 2 | % in KEV | **1,806 of 413,855 = 0.44%** (about 1 in 229); highest year 2021 with 1.07% |
| 3 | Days to KEV | All KEV: median **210** days. Published since 2022: median **7** days, **66%** within 30 days; within-30-days share rose from 52% (2022) to 82% (2026) |
| 4 | Vendors / CWEs | Top 3 vendors = **33%** of KEV (Microsoft 391, Cisco 104, Apple 96). Most KEV CVEs: CWE-787 (141); highest rate: CWE-502 (2.09%) |
| 5 | CVSS as predictor | Patching Critical+High = **54%** of CVEs, catches 89% of KEV, but only **0.90%** of the patched CVEs are in KEV. Same number by EPSS catches 99%. AUC: CVSS **0.73**, EPSS (today's score) 0.96 |
| 6 | EPSS vs KEV | KEV CVEs in EPSS top 10%: **55% (Dec 2021) → 86% (Nov 2026)**. Before KEV listing, **46%** were already in the top 10% (median percentile 0.87). 4 model changes marked |

Honest caveats are written in the notebook next to each chart (KEV is a floor; the 2022+ cut for Q3; recent years have had less time; Q5 uses today's EPSS, which is after most KEV listings, so Q6 checks EPSS *before* listing).

## Waiting for Naman ⏳

1. **Run it yourself** in Jupyter or VS Code: open `analytics/01_cve_eda.ipynb` → *Restart & Run All*. (Jupyter is free: `.venv/bin/python -m pip install notebook`, then `.venv/bin/jupyter notebook analytics/01_cve_eda.ipynb`. Or, with no Jupyter: `.venv/bin/python -m analytics.run_notebook analytics/01_cve_eda.ipynb`.)
2. **Write the 6 takeaways** in your own words (the ✍️ cells). Claude deliberately did not write them: interviewers will ask about them.
3. Pick the 3 findings for the LinkedIn post (last cell).

**Understand it:** if CVSS is a weak predictor, why do so many companies still patch by CVSS alone?
