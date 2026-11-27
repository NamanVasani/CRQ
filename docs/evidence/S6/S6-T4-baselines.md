# S6-T4 evidence: baselines

**Date:** 28 November 2026 · **Branch:** `s6-t4-baselines`

## What was built

- `ml/metrics.py`: PR-AUC, ROC-AUC, recall@k, precision@k (k = 100, 1,000 and top 1%), Brier score and a bootstrap range for PR-AUC. **No accuracy.** Tied scores are shared out fairly at the cut-off, so no model gains from row order.
- `ml/baselines.py`: the 3 baselines, and `epss_at_prediction`: each CVE's EPSS **from the monthly snapshot of its prediction date** (read from the raw Stage 5 EPSS files), never today's score.
- `ml/pipeline.py`: load → label → split, and the baseline table.
- `tests/test_ml_baselines.py`: 4 tests (metrics checked by hand; the EPSS score really is the one from the prediction-date file, not today's).

## The baseline table (test period 1 Jul 2024 → 27 Nov 2025: 61,998 CVEs, 114 positives)

```sh
.venv/bin/python -m ml.baselines
```

| Model | PR-AUC | ROC-AUC | Recall@100 | Recall@1000 | Recall@top 1% | Precision@100 | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|
| CVSS only | 0.006 | 0.739 | 0.019 | 0.088 | 0.069 | 0.022 | — |
| Logistic regression | 0.009 | 0.804 | 0.026 | 0.114 | 0.070 | 0.030 | — |
| EPSS (on prediction date) | 0.047 | 0.678 | 0.088 | 0.219 | 0.175 | 0.100 | 0.002 |

How to read it:
- **A random guess has PR-AUC ≈ 0.002** (the positive rate, 114 / 61,998). All three beat it.
- **EPSS is clearly the best ranker of the top**: of its top 1,000 CVEs (1.6% of all), 22% of the later-exploited CVEs are there; its top 100 holds 10 real positives.
- **CVSS alone is weak**: a high CVSS score is common (thousands of 9.8s), so it can't pick the few that get exploited.
- **ROC-AUC tells a different story** (logistic regression 0.80 > EPSS 0.68). EPSS had **no score yet** on the prediction date for 1,698 test CVEs (4 of them positives), and gives a tiny score to most of the rest, so the bottom of its ranking is a big tie. ROC-AUC rewards ordering the whole list; PR-AUC and recall@k reward the top, which is what a security team uses. We judge on PR-AUC and recall@k.
- Brier is shown only for EPSS: CVSS/10 and the balanced logistic regression are not probabilities.

**Fairness rule used:** EPSS gets the score it gave on the prediction date (0 to 30 days after publication, median 16 days). Today's EPSS would have seen the attacks happen and would look unfairly good.

## Your check (Naman) ⏳ waiting for you

The baseline table is in the model card (section 4).

**Understand it:** why include EPSS, even though it might beat us?
(Because "our model scored 0.05" means nothing alone. EPSS is what the industry already uses for free;
the honest question is whether our model adds anything on top of it.)
