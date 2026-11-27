# Model card: CRQ exploit-prediction model

**Status:** being built in Stage 6. Sections are filled task by task.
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
