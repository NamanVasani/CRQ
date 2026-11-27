# S6-T5 evidence: main model (LightGBM)

**Date:** 28 November 2026 · **Branch:** `s6-t5-lightgbm`

## What was built

- `ml/model.py`: LightGBM with
  - **class-imbalance handling**: `scale_pos_weight` (1 = normal, 25 = a positive counts 25×) is part of the tuning grid;
  - **tuning by time-ordered folds**: 12 settings × 3 folds inside the training period (fit on older blocks, check on the next newer block), judged by PR-AUC;
  - **calibration** (Platt scaling on the out-of-fold scores) so the output is a real probability;
  - fixed seed (42), LightGBM deterministic mode, fixed thread count.
- `ml/train.py`: `python -m ml.train --evaluate` trains, saves `ml/models/crq_model.txt` (ignored by Git) and `ml/models/metrics.json` (kept in Git: version **crq-exploit-v1**, data dates, chosen settings, tuning table, all test metrics).
- `tests/test_ml_train.py`: 6 tests on the synthetic table (saved with version and dates, learns, outputs probabilities, calibration by hand, two runs give identical metrics).

## Run (real data, 28 Nov 2026, about 1 minute)

```
$ .venv/bin/python -m ml.train --evaluate
Data: 42,576 training CVEs (89 positives), 61,998 test CVEs (114 positives)
Model crq-exploit-v1: trained on CVEs published 2021-11-01 → 2023-07-01, tested on 2024-07-01 → 2025-11-27
Chosen settings: {'min_child_samples': 100, 'num_leaves': 15, 'scale_pos_weight': 1} · 2078 features
```

| Model | PR-AUC | ROC-AUC | Recall@100 | Recall@1000 | Recall@top 1% | Precision@100 | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|
| **CRQ model (LightGBM)** | **0.054** | **0.845** | 0.088 | **0.272** | **0.246** | 0.100 | 0.002 |
| CVSS only | 0.006 | 0.739 | 0.019 | 0.088 | 0.069 | 0.022 | — |
| Logistic regression | 0.009 | 0.804 | 0.026 | 0.114 | 0.070 | 0.030 | — |
| EPSS (on prediction date) | 0.047 | 0.678 | 0.088 | 0.219 | 0.175 | 0.100 | 0.002 |

## Tuning (time-ordered folds inside the training period)

| num_leaves | min_child_samples | scale_pos_weight | CV PR-AUC |
|---:|---:|---:|---:|
| 15 | 100 | 1 | 0.1692 |
| 7 | 100 | 25 | 0.1649 |
| 31 | 100 | 1 | 0.1641 |
| 15 | 20 | 1 | 0.1613 |
| 7 | 20 | 1 | 0.1567 |
| 31 | 20 | 1 | 0.1433 |
| 7 | 100 | 1 | 0.1413 |
| 15 | 100 | 25 | 0.1396 |
| 31 | 20 | 25 | 0.1391 |
| 15 | 20 | 25 | 0.1373 |
| 7 | 20 | 25 | 0.1326 |
| 31 | 100 | 25 | 0.1108 |

The folds chose **no extra weight for positives** (`scale_pos_weight` = 1) with 15 leaves.

## Honest first reading (full evaluation in S6-T6)

- On the test period the model is **slightly ahead of EPSS** on PR-AUC (0.054 vs 0.047) and recall at
  the top 1,000 (27% vs 22%), and level at the top 100 (both 10 hits).
- With only 114 test positives, a gap this small may be **luck**; S6-T6 measures the uncertainty.
- The tuning score (about 0.16) is much higher than the test score (0.054). Reasons: tuning folds have
  no gap between fit and check blocks, and newer CVEs differ from older ones (drift). The test number
  is the honest one.

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m ml.train --evaluate   # prints metrics next to the baselines
```

**Understand it:** why is accuracy a bad metric when fewer than 1 in 100 are positive?
(Saying "no" for every CVE is 99.8% accurate here and finds zero exploited CVEs.)
