# Stage 6 guide: ML exploit-prediction model 🤖

**Goal:** your **own** model that predicts "will this CVE be exploited?", evaluated honestly and used inside CRQ as a **second opinion** next to EPSS.
**Time:** about 3–4 weeks at 20 hours a week.
**Starts after:** Gate G5 (the EDA notebook; this stage reuses its dataset).

## Why this stage matters

This is the **ML portfolio piece**. It shows you can do the whole job properly:
define the problem → build features without cheating → split by time → beat simple baselines → compare against the industry model (EPSS) → **report honestly, even if you lose** → ship it into a real product.

Most student ML projects skip the honest parts. Doing them is what makes this stand out.

> **Analogy:** predicting which students will top the board exam. You may only use what was known
> **before** the exam (marks so far), never the result itself. Using the result would be cheating.
> In ML this cheating is called **leakage**, and avoiding it is the most important skill in this stage.

## How we work in this stage

| Who | Does what |
|---|---|
| **Claude** | Builds code and runs experiments, explains every metric in plain words |
| **You** | Make the problem decisions (label, N days), read every result, write the model card summary |

**One task = one branch → one PR → check → merge → next task.**

## Golden rules for this stage

1. **No leakage:** only use information available **when the prediction is made**.
2. **Split by time, never randomly.** Train on older CVEs, test on the newest.
3. **Always compare with baselines and EPSS.** "Our model scored 0.4" means nothing alone.
4. **Report weaknesses openly** in the model card.
5. **CRQ works without the model.** It's an optional, documented input; with it switched off, results are exactly the same as before Stage 6.
6. **Reproducible:** one command rebuilds the model and the metrics.

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S6-T1 | Define the problem (label) | **You decide** · Claude explains | ✅ built (N = 365 proposed; ⏳ Naman confirms N) |
| S6-T2 | Features without leakage | Claude builds · you check | ✅ built (⏳ your check) |
| S6-T3 | Time-based split | Claude builds · you check | ✅ built (⏳ your check) |
| S6-T4 | Baselines (CVSS, logistic regression, EPSS) | Claude builds · you check | ✅ built (⏳ your check) |
| S6-T5 | Main model (LightGBM) | Claude builds · you check | ✅ built (⏳ your check) |
| S6-T6 | Honest evaluation + model card | Together | ✅ built (⏳ you write the 3-line summary) |
| S6-T7 | Use inside CRQ ("CRQ model: X%") | Claude builds · you check | ✅ built (⏳ your check in the browser) |
| S6-T8 | One-command retraining | Claude builds · you check | ✅ built (⏳ your check) |

## New words in this stage

| Word | Meaning |
|---|---|
| **Label** | The answer the model learns, here: "added to KEV within N days" (yes/no) |
| **Feature** | An input fact the model uses (CVSS parts, weakness type, vendor …) |
| **Leakage** | Accidentally giving the model information from the future (cheating) |
| **Baseline** | A simple model to beat; if you can't beat it, the fancy model is useless |
| **LightGBM** | A fast, strong model built from many small decision trees |
| **Class imbalance** | Very few positives (well under 1% of CVEs ever reach KEV), so a model that always says "no" looks over 99% accurate |
| **PR-AUC** | A score for how well the model finds the rare positives (better than accuracy here) |
| **Recall@top-k** | Of all exploited CVEs, how many are in the model's top k picks |
| **Calibration** | When the model says 30%, does it really happen about 30% of the time? |
| **SHAP** | A way to show which features pushed a prediction up or down |
| **TF-IDF** | A way to turn description text into numbers by counting important words |
| **Model card** | A document describing the model: data, label, metrics, limits, intended use |

---

## S6-T1 · Define the problem

**What and why.** Decide the label: "added to KEV within **N days** of publication" (e.g. N = 365). Write down what counts as positive and why, in `ml/models/model_card.md`.

**Your check:** read the definition and confirm you agree with N.

**Understand it**
- Why does N matter? What changes if N = 30 instead of 365?

**Evidence:** `ml/models/model_card.md` (problem section)

---

## S6-T2 · Features without leakage

**What and why.** Features: CVSS vector parts, CWE, vendor/product popularity, age, number and type of references (exploit links, advisories), description text (TF-IDF). A **leakage checklist** confirms each feature was known at prediction time.

**Your check**
```sh
.venv/bin/python -m pytest -v -k leakage
```

**Understand it**
- Why is "a reference link to an exploit, added 2 years later" a leak?

**Evidence:** `docs/evidence/S6/S6-T2-features.md` (checklist)

---

## S6-T3 · Time-based split

**What and why.** Train on older CVEs, test on the newest year(s). A random split would let the model "see the future" and look better than it really is.

**Careful:** the test period must end **at least N days before today**. A CVE published last month hasn't had N days to reach KEV yet, so it would wrongly count as "not exploited".

**Your check:** the split dates are written in the model card.

**Understand it**
- Why does a random split give falsely good results here?

**Evidence:** `docs/evidence/S6/S6-T3-split.md`

---

## S6-T4 · Baselines

**What and why.** Three simple models: **CVSS only**, **logistic regression**, and **EPSS** (the industry model). Their scores go in one table.

**Fair comparison:** EPSS scores are updated every day using later attack data. So we use each CVE's EPSS score **from the same date our model makes its prediction** (from the EPSS history built in Stage 5), never today's score.

**Your check:** the baseline table is in the model card.

**Understand it**
- Why include EPSS, even though it might beat us?

**Evidence:** `docs/evidence/S6/S6-T4-baselines.md`

---

## S6-T5 · Main model (LightGBM)

**What and why.** Train LightGBM with class-imbalance handling, tuned using time-series cross-validation. Save it with its version and training data dates.

**Your check**
```sh
.venv/bin/python -m ml.train --evaluate   # prints metrics next to the baselines
```

**Understand it**
- Why is accuracy a bad metric when fewer than 1 in 100 are positive?

**Evidence:** `docs/evidence/S6/S6-T5-model.md`

---

## S6-T6 · Honest evaluation and model card

**What and why.** PR-AUC, recall@top-k, precision@k, a calibration plot and SHAP feature importance. **Compare against EPSS even if we lose**, and list the model's weaknesses.

**Your check:** read the model card and write its 3-line summary yourself.

**Understand it**
- If EPSS wins, is the project a failure? (Hint: no. Why not?)

**Evidence:** `ml/models/model_card.md` (complete)

---

## S6-T7 · Use inside CRQ

**What and why.** A `mlscore/` module loads the model. Each finding shows **"CRQ model: X%"** next to EPSS. It's used in λ only as an optional, documented input.

**Your check**
```sh
.venv/bin/python -m pytest -v -k mlscore   # model off → results unchanged
```
See both scores in the browser.

**Understand it**
- Why must CRQ give the same results with the model switched off?

**Evidence:** `docs/evidence/S6/S6-T7-integration.md` (with screenshot)

---

## S6-T8 · One-command retraining

**What and why.** `python -m ml.train` rebuilds the model from raw data. A fresh rebuild must reproduce the metrics within a small tolerance.

**Your check**
```sh
.venv/bin/python -m ml.train   # metrics match the model card within tolerance
```

**Understand it**
- Why does reproducibility matter for a model used in money decisions?

**Evidence:** `docs/evidence/S6/S6-T8-retrain.md`

---

## Gate G6: Stage 6 is complete when ALL are true

> **Status (28 Nov 2026):** all 8 tasks are built and merged (PRs #47–#54). The gate is **not passed yet**: it needs your checks (marked ⏳ above), your N decision, your 3-line model-card summary, and your own explanation of leakage, PR-AUC and calibration.

- [ ] The model card is complete (label, features, split, metrics, limits)
- [ ] Evaluation is time-split and compared with baselines **and EPSS**
- [ ] The model works inside CRQ, and CRQ works without it
- [ ] One command reproduces the model and metrics
- [ ] You can explain leakage, PR-AUC and calibration in your own words

Say **"Stage 6 done, please verify"**.

## What you can say in interviews after Stage 6

- "I built an exploit-prediction model with a strict time-based split and a leakage checklist, and benchmarked it against EPSS."
- "I used PR-AUC, recall@k and calibration because positives are rarer than 1 in 100, so accuracy would be meaningless."
- "I shipped it as an optional, explainable second opinion inside a real product, with a full model card."
