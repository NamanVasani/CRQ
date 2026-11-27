# S6-T3 evidence: time-based split

**Date:** 28 November 2026 · **Branch:** `s6-t3-split`

## What was built

- `ml/split.py`: `split_dates`, `make_split` (train / test by publication date), `deploy_rows` (rows for the model CRQ uses) and `time_folds` (time-ordered folds for tuning in S6-T5; never random).
- `tests/test_ml_split.py`: 5 tests (every training row is older than every test row, its label was known before the test started, the test ends N days before the KEV date, folds always check on later rows).

## The split (real data, KEV catalogue of 27 Nov 2026, N = 365)

| Part | Published | CVEs | Positives | Rate |
|---|---|---:|---:|---:|
| **Train** | 1 Nov 2021 → 1 Jul 2023 | 42,576 | 89 | 0.21% |
| Gap (not used) | 2 Jul 2023 → 30 Jun 2024 | 34,949 | 54 | — |
| **Test** | 1 Jul 2024 → 27 Nov 2025 | 61,998 | 114 | 0.18% |
| Model CRQ uses (S6-T7) | 1 Nov 2021 → 27 Nov 2025 | 139,523 | 257 | 0.18% |

**Why the gap?** A training CVE's label is only known 365 days after it was published. A model
switched on on 1 July 2024 could only have learned from CVEs whose 365 days were over by then
(published up to 1 July 2023). Without the gap, the training labels would contain KEV entries
added during the test period: a quiet way of seeing the future.

**Why does the test end on 27 Nov 2025?** That is 365 days before the KEV catalogue date. A CVE
published later hasn't had its full 365 days, so "not in KEV" would wrongly mean "not exploited".

**Honest note:** 89 training positives and 114 test positives are small numbers. Metrics on 114
positives move by several points if a handful of CVEs change, so S6-T6 reports uncertainty ranges.

## Your check (Naman) ⏳ waiting for you

The split dates are in the model card (section 3).

**Understand it:** why does a random split give falsely good results here?
(Random mixing puts CVEs from the same month, vendor and bug wave in both train and test, and lets
training labels come from the future. The model then "recognises" the test instead of predicting it.)
