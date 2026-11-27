# S6-T6 evidence: honest evaluation and model card

**Date:** 28 November 2026 · **Branch:** `s6-t6-evaluation`

## What was built

- `ml/evaluate.py`: paired bootstrap against EPSS (1,000 resamples), calibration groups and plot, SHAP importance (LightGBM's built-in TreeSHAP), and a re-run **without `n_references`** (the riskiest feature).
- `ml/train.py` now writes all of it into `ml/models/metrics.json` and the plot `S6-T6-calibration.png` (this folder).
- `ml/models/model_card.md` is complete: sections 6 (evaluation), 7 (weaknesses), 8 (intended use), 9 (rebuild), plus an empty summary for Naman.
- `tests/test_ml_evaluate.py`: 3 tests.

## The main results (test period, 114 positives)

- **CRQ model vs EPSS: a tie within luck.** PR-AUC 0.054 vs 0.047; the 95% range of the difference is −0.048 to +0.056; the model wins in 59% of resamples.
- **The model's lead depends on a risky feature.** The top SHAP feature is the number of reference links, which can grow after attacks start. Without it: PR-AUC 0.042, slightly **behind** EPSS. CRQ will therefore use the version **without** it (S6-T7).
- **Calibration:** the CVEs it scores 1% or more had a 1.3% real rate against 3.3% predicted: the top numbers are 2–3× too high.
- Beyond references, the model relies on vendor/product history (earlier CVEs and KEV entries) and words like "remote" and "unauthenticated".

![calibration](S6-T6-calibration.png)

## Your check (Naman) ⏳ waiting for you

Read `ml/models/model_card.md` and write its 3-line summary yourself (the box at the top).

**Understand it:** if EPSS wins, is the project a failure? (No. EPSS is built by a team with paid
attack data; matching it with free public data, and showing honestly where and why we fall short, is
the result. A second opinion that agrees most of the time and disagrees on a few CVEs is still useful.)
