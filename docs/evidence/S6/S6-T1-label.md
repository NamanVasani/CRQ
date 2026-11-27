# S6-T1 evidence: the label definition

**Date:** 28 November 2026 · **Branch:** `s6-t1-label`

## What was built

- `ml/labels.py`: the label "added to KEV within N days of publication" (N = 365), the prediction
  date (first monthly EPSS snapshot on or after publication) and the 4 rules for leaving CVEs out
  (already in KEV, too new, published before KEV existed, no snapshot).
- `ml/models/model_card.md`, section 1: the definition, why KEV, and why N = 365, with real counts.
- `tests/ml_synth.py`: a small synthetic CVE table (3,000 rows) used by all Stage 6 tests. No network, no real data.
- `tests/test_ml_labels.py`: 4 tests.

## Real numbers (27 Nov 2026 dataset, N = 365)

```
used:                                    139,523 CVEs (257 positives, 0.18%)
published before KEV existed:            163,435
too new (365 days not over yet):          95,525
no EPSS snapshot on or after publication: 15,038
already in KEV at prediction time:           334
```

## Your check (Naman) ⏳ waiting for you

Read section 1 of `ml/models/model_card.md` and confirm N = 365.

**Understand it:** why does N matter? What changes if N = 30 instead of 365?
