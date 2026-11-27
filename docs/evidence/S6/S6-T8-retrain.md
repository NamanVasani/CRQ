# S6-T8 evidence: one-command retraining

**Date:** 28 November 2026 · **Branch:** `s6-t8-retrain`

## What was built

- `python -m ml.train` is now the **one command**: raw files → `cves.parquet` → labels → split →
  baselines → tuned LightGBM → evaluation → the model CRQ uses → metrics. It then compares the new
  metrics with the saved reference `ml/models/metrics.json` (in Git) and says whether they match
  within **±0.005**. If any metric moved more, it lists it and exits with code 1.
- `--reuse-dataset` skips the 3-minute dataset rebuild; `--evaluate` also prints the table.
- Raw files come from `python -m ml.download` (Stage 5; free, no key).
- `tests/test_ml_retrain.py`: 3 tests (a rebuild matches; a moved metric is caught; the one command runs dataset → train → save in that order).

## Real run (28 Nov 2026, about 3 minutes on the M-series Mac)

```
$ .venv/bin/python -m ml.train
Rebuilding the dataset from the raw files (ml/data/raw) …
NVD records read:     433,082 (rejected and left out: 19,227)
Rows in cves.parquet: 413,855 (one per CVE)
Published from 1988-10-01 to 2026-11-27
KEV entries: 1,808 (catalog 2026.11.27); matched to NVD rows: 1,806; not in NVD: 2
EPSS monthly snapshots: 67 (latest 2026-11-01)
Rows with EPSS: 398,763 · with CVSS: 409,429 · with a CWE: 352,184
Data: 42,576 training CVEs (89 positives), 61,998 test CVEs (114 positives)
Model crq-exploit-v1: trained on CVEs published 2021-11-01 → 2023-07-01, tested on 2024-07-01 → 2025-11-27
Chosen settings: {'min_child_samples': 100, 'num_leaves': 15, 'scale_pos_weight': 1} · 2078 features
CRQ uses crq-exploit-v1-deploy (trained on 2021-11-01 → 2025-11-27, no n_references): 413,855 CVEs scored → ml/models/crq_model_scores.csv.gz
Reproduced: all 22 saved metrics match within ±0.005.
```

The fresh rebuild gave a `metrics.json` **identical byte for byte** to the saved one (`git diff` empty):
fixed seeds, LightGBM's deterministic mode and a fixed thread count make it exact on this Mac. The
±0.005 tolerance is there for other machines or library versions, where tiny floating-point
differences are normal.

**Note:** when the raw files are downloaded again later, KEV and NVD will have changed, so the
metrics will move: that is new data, not a broken build. Re-run, read the new numbers, and commit the
new `metrics.json` together with an updated model card.

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m ml.train   # metrics match the model card within tolerance
```

**Understand it:** why does reproducibility matter for a model used in money decisions?
(If a ₹ number depends on a model, anyone must be able to rebuild that model and get the same
number. Otherwise nobody can check it, and a silent change could move a budget.)
