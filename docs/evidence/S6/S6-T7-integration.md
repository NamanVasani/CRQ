# S6-T7 evidence: the CRQ model inside CRQ

**Date:** 28 November 2026 · **Branch:** `s6-t7-mlscore`

## What was built

- `ml/train.py` now also builds the model CRQ uses (**crq-exploit-v1-deploy**): retrained on all 139,523 usable CVEs (257 positives) **without `n_references`**, and scores all 413,855 CVEs into `ml/models/crq_model_scores.csv.gz` (ignored by Git).
- `app/mlscore/`: reads that score list (no ML packages, no network needed inside CRQ). Switch `CRQ_ML_MODEL`:
  - `off`: nothing shown, nothing changes;
  - `show` (**default**): "CRQ model: X%" next to EPSS on every CVE (dashboard) and in each finding's evidence; **all ₹ numbers unchanged**;
  - `lambda`: an optional, documented λ input: each CVE uses the higher of EPSS and the CRQ model, and every λ sentence and snapshot says so.
- Wired into λ, findings, the dashboard, "explain this number", the λ API and assessment snapshots. Documented in `docs/lambda_rule.md`.
- Tests never read a locally built score list (`tests/conftest.py` points them to a missing file).
- `tests/test_mlscore.py`: 5 tests.

## The tests

```
$ .venv/bin/python -m pytest -v -k mlscore
test_mlscore_off_and_show_leave_every_result_unchanged PASSED
test_mlscore_lambda_mode_is_an_optional_labelled_input PASSED
test_mlscore_shown_next_to_epss PASSED
test_mlscore_texts PASSED
test_mlscore_browser_shows_both_scores PASSED
```

The first test compares **everything**: each asset's ALE, P50, P95, λ, curve; the company totals;
the snapshot input fingerprint and its re-run results; every finding's λ sentence; the λ explanation.
With no model, with `off` and with `show`, they are identical.

## Screenshot

Headless browser, temporary test database (not your real one), real model scores. (EPSS shows 20%
here because the test database uses a fixed 20% for every CVE.)

![dashboard with EPSS and CRQ model](S6-T7-dashboard.png)

ProxyLogon (CVE-2021-26855) shows only 0.5% and "older CVE than its training data": it was published
in March 2021, before the training period, which is exactly the weakness listed in the model card.

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m pytest -v -k mlscore   # model off → results unchanged
```

Then see both scores in the browser: run `.venv/bin/python -m ml.train` once (to build the score
list), then restart CRQ on port 8002 yourself and look at the CVE chips on the dashboard.

**Understand it:** why must CRQ give the same results with the model switched off?
(So the model can never silently change a ₹ number. Anyone can switch it off and get exactly the
pre-Stage-6 results, and every ₹ stays explainable.)
