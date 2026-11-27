# Model card: CRQ exploit-prediction model

**Status:** complete for Stage 6 (version crq-exploit-v1, data of 27 Nov 2026). Naman's own checks are marked ⏳.

## Summary (to be written by Naman, in his own words) ⏳

> _3 lines: what the model predicts, how it compares with EPSS, and its biggest limit._
> _(Claude's notes to help, not the summary: on the test year it ties with EPSS within luck;
> its small lead depends on a risky feature; CRQ shows it only as a second opinion.)_
**Owner:** Naman · **Built with:** Claude Code

---

## 1. The problem (S6-T1)

**Question the model answers:** "Will this CVE be added to CISA's KEV list (Known Exploited
Vulnerabilities) within **N = 365 days** of being published?"

| Item | Definition |
|---|---|
| **Positive (label = 1)** | The CVE was added to KEV on or before `published + 365 days` |
| **Negative (label = 0)** | The CVE was not in KEV by then (it may still be added later, or never) |
| **Prediction time** | The first monthly EPSS snapshot on or after the publication date (0 to about 31 days after publication). The model may only use what was known then. EPSS is compared on the same date (S6-T4). |
| **Left out: already in KEV** | CVEs that were already in KEV before the prediction time: there is nothing left to predict. |
| **Left out: too new** | CVEs published less than 365 days before the KEV catalogue date (27 Nov 2026): they have not had their full 365 days yet, so "not in KEV" would wrongly mean "not exploited". |
| **Left out: before KEV existed** | CVEs published before 1 Nov 2021. KEV started on 3 Nov 2021 and added hundreds of old CVEs at once, so their "days to KEV" measures the catalogue's start, not attacker speed (Stage 5 finding). |
| **Left out: no snapshot** | CVEs published after the newest EPSS snapshot (1 Nov 2026). |

Code: `ml/labels.py` · tests: `tests/test_ml_labels.py`.

### Why KEV as the "truth"?

KEV is a free, public, dated list of CVEs that the US government (CISA) confirmed are being
exploited in real attacks. Its limits (written down honestly):

- KEV is **incomplete**: many exploited CVEs never reach it (CISA lists only ones with a clear fix
  and confirmed exploitation, with a US-government focus). So a "negative" means "not confirmed in
  KEV", not "never exploited".
- EPSS (the industry model) is trained on a **different, wider** exploitation signal. So comparing our
  model with EPSS on KEV labels is fair but not identical to what EPSS was built for.

### Why N = 365 days? (proposed default; Naman to confirm)

Measured on the real dataset (27 Nov 2026 build), counting only usable CVEs:

| N | Usable CVEs | Positives | Positive rate |
|---|---:|---:|---:|
| 30 | 233,486 | 90 | 0.04% |
| 90 | 202,420 | 190 | 0.09% |
| 180 | 172,943 | 238 | 0.14% |
| **365** | **139,523** | **257** | **0.18%** |

- **Smaller N (e.g. 30)** answers "is this being exploited right now?", which is closer to EPSS's
  30-day window and more urgent, but gives only 90 positives: too few to learn from or to test on
  honestly, and the newest CVEs can be used sooner.
- **Larger N (365)** answers "will this matter within a year?", which matches CRQ's yearly ₹ loss.
  It gives the most positives (257), but the test period must end 365 days before today, so the
  newest year of CVEs can't be tested yet.
- Beyond 365 days the gain is small and the "too new" gap grows.

Either way, positives are **rarer than 1 in 500**. A model that always says "no" is over 99.8%
"accurate", which is why accuracy is never used here (S6-T4 onward uses PR-AUC and recall@k).

**⏳ Waiting for Naman:** read this section and confirm N = 365 (or pick another N; the code takes
N as a setting, `ml.labels.N_DAYS`).

---

## 2. Features (S6-T2)

78 numbers + 2,000 description words (TF-IDF), all known at prediction time:
CVSS score, version and vector parts; CWE (top 40); point-in-time vendor/product popularity
(earlier CVEs and earlier KEV entries only); number of reference links; description length and words.

**Left out on purpose (leaks):** exploit-link tag, anything from KEV, today's EPSS, last-modified date,
today's NVD status. The full leakage checklist is in `docs/evidence/S6/S6-T2-features.md` and in code
(`ml/features.py`, `LEAKAGE_CHECKLIST`); `pytest -k leakage` checks it.

---

## 3. Time-based split (S6-T3)

| Part | Published | CVEs | Positives |
|---|---|---:|---:|
| Train | 2021-11-01 → 2023-07-01 | 42,576 | 89 |
| Gap (not used: training labels must be known before the test starts) | 2023-07-02 → 2024-06-30 | 34,949 | 54 |
| Test | 2024-07-01 → 2025-11-27 (365 days before the KEV date 2026-11-27) | 61,998 | 114 |

The model CRQ uses (S6-T7) is retrained on every usable CVE published 2021-11-01 → 2025-11-27
(139,523 CVEs, 257 positives) with the same settings. Code: `ml/split.py`.

---

## 4. Baselines (S6-T4)

Test period 2024-07-01 → 2025-11-27: 61,998 CVEs, 114 positives (a random guess: PR-AUC ≈ 0.002).
EPSS uses each CVE's score **from its prediction date** (the monthly snapshot 0–30 days after
publication), never today's score. EPSS had not scored 1,698 test CVEs yet on that date (counted as 0).

| Model | PR-AUC | ROC-AUC | Recall@100 | Recall@1000 | Recall@top 1% | Precision@100 | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|
| CVSS only | 0.006 | 0.739 | 0.019 | 0.088 | 0.069 | 0.022 | — |
| Logistic regression | 0.009 | 0.804 | 0.026 | 0.114 | 0.070 | 0.030 | — |
| EPSS (on prediction date) | 0.047 | 0.678 | 0.088 | 0.219 | 0.175 | 0.100 | 0.002 |

Main metrics: **PR-AUC and recall@k** (they judge the top of the list, which is what a team acts on).
Brier only where the score is a real probability.

---

## 5. Main model (S6-T5)

**Version:** crq-exploit-v1 · LightGBM, 300 trees, learning rate 0.05, tuned on 3 time-ordered folds
(chosen: 15 leaves, min 100 CVEs per leaf, no extra positive weight) · Platt-calibrated · seed 42.
Trained on CVEs published 2021-11-01 → 2023-07-01. Details and the tuning table: `ml/models/metrics.json`.

| Model | PR-AUC | ROC-AUC | Recall@100 | Recall@1000 | Recall@top 1% | Precision@100 | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|
| **CRQ model (LightGBM)** | **0.054** | **0.845** | 0.088 | **0.272** | **0.246** | 0.100 | 0.002 |
| CVSS only | 0.006 | 0.739 | 0.019 | 0.088 | 0.069 | 0.022 | — |
| Logistic regression | 0.009 | 0.804 | 0.026 | 0.114 | 0.070 | 0.030 | — |
| EPSS (on prediction date) | 0.047 | 0.678 | 0.088 | 0.219 | 0.175 | 0.100 | 0.002 |

---

## 6. Honest evaluation (S6-T6)

All numbers: test period 2024-07-01 → 2025-11-27, 61,998 CVEs, 114 positives. Source: `ml/models/metrics.json`.

### 6.1 Are we better than EPSS? Not clearly.

| | PR-AUC | 95% range (1,000 bootstrap resamples) |
|---|---:|---|
| CRQ model | 0.054 | 0.023 – 0.101 |
| EPSS on the prediction date | 0.047 | 0.017 – 0.095 |
| Difference (CRQ − EPSS) | +0.007 | **−0.048 – +0.056** |

The CRQ model wins in **59%** of resamples. The range of the difference includes 0, so the honest
reading is: **a tie within luck**. 114 positives are too few to call a winner.

### 6.2 Recall and precision at the top

| | Top 100 | Top 1,000 | Top 1% (619) |
|---|---:|---:|---:|
| CRQ model: positives found (recall) | 10 (8.8%) | 31 (27.2%) | 28 (24.6%) |
| EPSS: positives found (recall) | 10 (8.8%) | 25 (21.9%) | 20 (17.5%) |

A team checking the model's top 1,000 new CVEs (1.6% of all) would have caught 31 of the 114 that
reached KEV; with EPSS, 25. Both miss most exploited CVEs.

### 6.3 The risky feature: number of references (ablation)

SHAP says the **biggest single driver is `n_references`** (mean |SHAP| 1.59; next: vendor's earlier
CVEs 0.37). That is the medium-risk feature from the leakage checklist: NVD keeps no dates for links,
and exploited CVEs collect more links (write-ups, advisories) **after** attacks start.

| Model | PR-AUC | Recall@1000 | ROC-AUC |
|---|---:|---:|---:|
| CRQ model (with n_references) | 0.054 | 0.272 | 0.845 |
| CRQ model **without** n_references | **0.042** | 0.211 | 0.860 |
| EPSS | 0.047 | 0.219 | 0.678 |

Without the risky feature, the model is **slightly behind EPSS** at the top. So part of its edge
may be leakage. **Decision: the model CRQ uses (S6-T7) is the safer version without
`n_references`.** It is reported here as the honest number.

### 6.4 Feature importance (SHAP, top 15, 3,000 test CVEs)

`n_references` 1.59 · `vendor_prior_cves` 0.37 · `product_prior_kev` 0.29 · `product_prior_cves` 0.26 ·
`vendor_prior_kev` 0.23 · word "remote" 0.15 · description length 0.13 · word "unauthenticated" 0.12 ·
word "access" 0.11 · word "allows" 0.10 · `cvss_score` 0.10 · word "vulnerability" 0.10 ·
word "component" 0.09 · word "file" 0.09 · word "service" 0.08.

Reading: after references, the model leans on **who made the product** (vendors and products that
already had CVEs and KEV entries) and on words like "remote" and "unauthenticated". CVSS matters less
than people expect.

### 6.5 Calibration

![calibration plot](../../docs/evidence/S6/S6-T6-calibration.png)

Test CVEs in 8 equal groups by predicted chance:
- In the 7 lower groups (97% of CVEs) predictions are tiny (under 0.2%) and the real rate is a bit
  **higher** than predicted (e.g. 0.05% predicted vs 0.17% real).
- In the top group the model is **too confident**: it predicts 1.7% on average, 0.9% happened.
- The 3,284 CVEs given 1% or more: 3.3% predicted on average, **1.3% happened** (43 positives).

So "CRQ model: 5%" should be read as "high for a CVE, roughly 2–3× too high as a number". The
calibration was learned on 2021–2023 CVEs; newer years have a lower KEV rate per CVE (many more CVEs
are published), which explains most of the drift.

---

## 7. Weaknesses (read before trusting a number)

1. **Few positives:** 89 to train, 114 to test. Every metric has a wide range (see 6.1).
2. **KEV is not "all exploitation":** it is incomplete and US-government focused. "Negative" means
   "not confirmed in KEV", not "safe". CRQ never shows a low score as "safe".
3. **Today's NVD values, not historical ones:** CVSS, CWE, vendor (CPE) and references come from the
   current NVD feed. NVD may have filled them in or changed them after the prediction time. The
   references count is the clearest case (6.3), so CRQ uses the model without it.
4. **Vendor popularity favours well-known vendors:** a brand-new product from a small vendor gets a
   low score even if its bug is serious.
5. **Calibration drifts** (6.5): the top scores are 2–3× too high on the newest CVEs.
6. **Tuning optimism:** the time-fold tuning score (≈0.16) is far above the test score (0.054);
   the folds had no gap and older CVEs differ from newer ones.
7. **Only CVEs from Nov 2021 on** were used. Scores for older CVEs are extrapolation.
8. **EPSS comparison caveat:** EPSS predicts exploitation in the next 30 days from a wider signal;
   KEV-in-365-days is our question, not EPSS's. EPSS also had no score yet for 1,698 test CVEs on
   their prediction date (counted as 0).

## 8. Intended use

- **Yes:** a **second opinion next to EPSS** in CRQ, to spot new CVEs that may deserve a closer look,
  and as a portfolio example of honest ML.
- **No:** not a replacement for EPSS or KEV, not a "safe" signal, not for CVEs already in KEV
  (they are known exploited), not as the only input to a ₹ decision. In CRQ it is off for λ by default.

## 9. How to rebuild

One command, from the raw public files (`python -m ml.download` fetches them, free):

```sh
.venv/bin/python -m ml.train        # raw → dataset → model → metrics; checks them against metrics.json (±0.005)
```

The 28 Nov 2026 rebuild reproduced `metrics.json` exactly (S6-T8 evidence).

---

## 10. The model inside CRQ (S6-T7)

CRQ uses **crq-exploit-v1-deploy**: the same settings, retrained on every CVE whose 365 days are over
(published 2021-11-01 → 2025-11-27: 139,523 CVEs, 257 positives), **without `n_references`** (6.3).
It scores all 413,855 CVEs into `ml/models/crq_model_scores.csv.gz` (ignored by Git). CVEs published
before 2021-11-01 are marked "less reliable". Shown as "CRQ model: X%" next to EPSS; used in λ only if
`CRQ_ML_MODEL=lambda` (off by default). See `docs/lambda_rule.md`.
