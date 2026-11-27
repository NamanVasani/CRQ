# Stage 5 guide: data analytics, a public EDA notebook 📊

**Goal:** a standalone **portfolio piece for data-analyst roles**, built from the same public data CRQ uses.
**Time:** about 2 weeks at 20 hours a week.
**Starts after:** Gate G4 (risk engine v2).

## Why this stage matters

This stage is **for your career** as much as for CRQ. Recruiters for data roles want to see that you can:
take messy real data → clean it → ask good questions → answer with charts → explain the findings simply.

Here, the data is every public CVE (more than 250,000), the KEV list and EPSS history. The findings also make CRQ stronger, because they show **why** CRQ uses EPSS and KEV instead of trusting CVSS alone.

> **Analogy:** before a cricket coach picks a team, they study years of match data.
> This stage studies years of vulnerability data before Stage 6 builds a prediction model.

## How we work in this stage

This stage is more **you** than Claude, because it's your portfolio:

| Who | Does what |
|---|---|
| **Claude** | Builds the dataset, sets up the notebook, explains each step and each chart |
| **You** | Run the notebook, read every chart, **write the 2-line takeaways in your own words**, post it publicly |

**One task = one branch → one PR → check → merge → next task.**

## Golden rules for this stage

1. **Every claim has a chart and a number.** No "it seems like…".
2. **The notebook runs top to bottom from scratch.** No hidden steps.
3. **Takeaways in your words.** Interviewers ask about them, so you must own them.
4. **Large data stays out of Git** (`ml/data/` is ignored); a script rebuilds it.

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S5-T1 | Build the dataset (CVE + KEV + EPSS) | Claude builds · you check | ✅ built (413,855 CVEs) · your check ⏳ |
| S5-T2 | Answer 6 questions with charts | Together · **you write takeaways** | ✅ charts + numbers built · your takeaways ⏳ |
| S5-T3 | Publish (GitHub, Kaggle, LinkedIn) | **You** · Claude helps | ✅ publish kit ready · publishing by you ⏳ |

## New words in this stage

| Word | Meaning |
|---|---|
| **EDA** | Exploratory Data Analysis: looking at data with charts to understand it |
| **Notebook (Jupyter)** | A file mixing code, charts and text, run step by step |
| **Tidy table** | One row per thing (one CVE), one column per fact |
| **Parquet** | A compact, fast file format for big tables |
| **CWE** | The *type* of weakness, e.g. CWE-79 = cross-site scripting |
| **Takeaway** | The one thing a reader should remember from a chart |

---

## S5-T1 · Build the dataset

**What and why.** Combine all NVD CVEs, the KEV list and EPSS history into **one tidy table**: `ml/data/processed/cves.parquet`. A script (`python -m ml.build_dataset`) rebuilds it from raw downloads.

**Your check**
```sh
.venv/bin/python -m ml.build_dataset     # prints row count and date range
```

**Understand it**
- Why is "one row per CVE" easier to analyse than three separate files?

**Evidence:** `docs/evidence/S5/S5-T1-dataset.md` (row counts, date range)

---

## S5-T2 · Answer 6 questions with charts

1. How many CVEs are published each year?
2. What % of CVEs are **known** to be exploited (listed in KEV)? (The true share is higher: KEV lists only exploitation that has been confirmed.)
3. How many days from publication to KEV, and is it getting faster?
4. Which vendors and weakness types (CWE) are exploited most?
5. Is CVSS severity a good predictor of exploitation? *(Spoiler: weak. That's the point.)*
6. How does EPSS compare with KEV over time?

Each question gets: **a chart, a number, and a 2-line takeaway written by you.**

**Your check:** run the notebook top to bottom (Kernel → Restart & Run All) with no errors.

**Understand it**
- If CVSS is a weak predictor, why do so many companies still patch by CVSS alone?

**Evidence:** `analytics/01_cve_eda.ipynb`

---

## S5-T3 · Publish it

**What and why.** Clean the notebook and publish it on **Kaggle** and in a separate small **public** GitHub repo (e.g. `NamanVasani/cve-eda`). The CRQ repo is private, so nobody else could open it there. Write a **LinkedIn post** with 3 key findings, and add the public links to CRQ's README and (later) the landing page.

**Your check:** the links open for someone who isn't logged in.

**Understand it**
- Which of your 6 findings would surprise a bank's IT head most?

**Evidence:** `docs/evidence/S5/S5-T3-publish.md` (links)

---

## Gate G5: Stage 5 is complete when ALL are true

- [ ] The notebook runs top to bottom from scratch
- [ ] Every claim is backed by a chart and a number
- [ ] The takeaways are in your own words, and you can explain each one
- [ ] It's public on Kaggle and in its own public GitHub repo, and linked in the README
- [ ] The LinkedIn post is published

Say **"Stage 5 done, please verify"**.

## What you can say in interviews after Stage 5

- "I analysed more than 250,000 CVEs with KEV and EPSS and showed that CVSS alone is a weak predictor of real exploitation."
- "I built a reproducible data pipeline and a public notebook where every claim has a chart."
