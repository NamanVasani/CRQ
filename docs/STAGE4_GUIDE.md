# Stage 4 guide: risk engine v2

**Goal:** correct, **explainable ₹ numbers**, including risks that are not CVEs (phishing, ransomware …).
**Time:** about 2–3 weeks at 20 hours a week.
**Starts after:** Gate G3 (threat intel and matching).

## Why this stage matters

After Stage 3, CRQ knows **which** weaknesses affect the customer. Stage 4 makes the **money answer** trustworthy:

- every ₹ number can be clicked and explained (inputs → formula → result),
- risks that aren't software bugs are included, because most small-company losses come from phishing and ransomware,
- security controls the customer already has (MFA, backups) lower the risk visibly,
- the same inputs always give the same result, and old results are never changed.

> **Analogy:** a good CA doesn't just say "your tax is ₹1.2 lakh". They show each line of the calculation,
> and last year's return stays exactly as filed. Stage 4 brings CRQ to that standard.

## What Stage 3 left you (the starting point)

| Stage 3 gave us | What it means for Stage 4 |
|---|---|
| `findings` table: asset → software → CVE → label (`affected`, `possibly_affected`, `not_affected`, `unknown`), with its reason, ranges, source and data date | λ (S4-T1) is built from findings, not from the old hand-typed `known_cves` |
| The risk maths already counts `affected` and `possibly_affected` | S4-T1 decides how much weight a "possibly" finding gets, and labels that choice |
| EPSS (chance of exploitation) and KEV (exploited in the wild) are cached per CVE | Natural inputs for the attack rate λ; every number shows its source and date |
| Software that CRQ can't check (no NVD name, e.g. Tally, Windows 10/11) still uses its hand-typed CVE list | Keep this fallback visible; never let it drop to ₹0 silently |
| Red Hat packages always stay "possibly affected" (no Red Hat advisories yet) | Treat them like other "possibly" findings |
| A daily refresh at 03:15 and a `jobs` table | Results change when the data changes, so S4-T4's frozen snapshots must store the data date they used |
| Tests use recorded feed answers; Playwright drives a hidden browser | Use the same patterns; there is one known slow browser test (S2 dropdown) that may need a retry when the Mac is busy |

## How we work in this stage

Same as before. Tasks marked 🧪 are maths-heavy: read **What and why** slowly, and ask about anything unclear.
**One task = one branch → one PR → check → merge → next task.** Short report after every task.

## Golden rules for this stage

1. **Every number is explainable.** If CRQ can't explain a number, it doesn't show it.
2. **Defaults are labelled.** Numbers from public reports say so (e.g. "default from the Verizon DBIR report, change if you know better").
3. **The user can override.** The customer knows their business better than any default.
4. **No negative or NaN results, ever** (the Stage 1 property tests keep running).
5. **Reproducible:** same inputs + same seed = same result.

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S4-T1 | λ (yearly attack rate) rule v1 | Claude builds · you check | ✅ built (PR #37) · your check waiting |
| S4-T2 | Non-CVE scenarios (phishing, ransomware …) | Claude builds · you check | ✅ built (PR #38) · your check waiting |
| S4-T3 | Controls questionnaire (MFA, backups …) | Claude builds · you check | ✅ built (PR #39) · your check waiting |
| S4-T4 | Assessments as frozen snapshots | Claude builds · you check | ✅ built (PR #40) · your check waiting |
| S4-T5 | Convergence and ± error | Claude builds · you check | ✅ built (PR #41) · your check waiting |
| S4-T6 | Sensitivity analysis (tornado chart) | Claude builds · you check | ✅ built (PR #42) · your check waiting |
| S4-T7 | "Explain this number" panel | Claude builds · you check | ✅ built (PR #43) · your check waiting |

## New words in this stage

| Word | Meaning |
|---|---|
| **λ (lambda)** | How many times per year a bad event is expected (e.g. 0.3 = about once in 3 years) |
| **Heuristic** | A sensible rule of thumb, written down openly, not a perfect law |
| **Scenario** | A type of incident: phishing, ransomware, stolen password, misconfiguration, supplier breach |
| **Control** | A protection: MFA, backups, EDR (antivirus+), fast patching, staff training |
| **Reduction factor** | How much a control lowers risk, e.g. MFA × 0.3 for stolen passwords |
| **Snapshot / immutable** | A saved result that can never be edited afterwards |
| **Hash** | A short fingerprint of the inputs; same inputs → same fingerprint |
| **Convergence** | Running more simulated years until the answer stops moving |
| **Monte Carlo error (±)** | How much the answer could wobble just because of randomness |
| **Sensitivity / tornado chart** | Which input moves the result most, drawn as bars from biggest to smallest |

---

## S4-T1 · λ (yearly rate) rule v1

**What and why.** Today the yearly rate starts from a fixed number per criticality tier (critical 1.2, high 0.6, medium 0.2), is multiplied for internet exposure (×1.5) and KEV (×2.5), and then by the EPSS-based chance. That rule is hidden in code. v1 writes the rule down as **code plus a document** with a version number, built from KEV, EPSS and internet exposure (and later the Stage 6 ML score). Each finding shows its λ and how it was built. The user can override it.

**Careful:** EPSS is the chance of exploitation in the **next 30 days**, not per year. Any conversion to a yearly rate is shown and labelled **"heuristic"** (plan section 2.6).

**Your check**
```sh
.venv/bin/python -m pytest -v -k lambda
```
Click a finding: you see "λ = 0.45 because KEV × internet-facing …".

**Understand it**
- Why give the rule a version number?

**Evidence:** `docs/evidence/S4/S4-T1-lambda.md`

---

## S4-T2 · Non-CVE scenarios

**What and why.** Five scenarios with simple defaults from public reports, each **labelled as a default**. They appear **separately** from CVE risk, so the customer sees both kinds.

**Your check**
```sh
.venv/bin/python -m pytest -v -k scenarios
```

**Understand it**
- Why might phishing cost a small company more than any single CVE?

**Evidence:** `docs/evidence/S4/S4-T2-scenarios.md`

---

## S4-T3 · Controls questionnaire

**What and why.** Simple yes/no questions: MFA on email? Offline backups? EDR? Patches within 30 days? Staff training? Each "yes" applies a **documented** reduction factor to the related risks.

**Your check**
```sh
.venv/bin/python -m pytest -v -k controls   # MFA on → stolen-password risk goes down, factor shown
```

**Understand it**
- Why must the reduction factor be shown, not hidden?

**Evidence:** `docs/evidence/S4/S4-T3-controls.md`

---

## S4-T4 · Assessments as frozen snapshots

**What and why.** Each run is saved with: input hash, random seed, number of simulated years, model version and data dates. Old results are **never** changed; new runs create new snapshots. This gives history ("risk last month vs now").

**Your check**
```sh
.venv/bin/python -m pytest -v -k snapshot   # same inputs → same results; old ones unchanged
```

**Understand it**
- Why must an old report never change, even after we fix a bug?

**Evidence:** `docs/evidence/S4/S4-T4-snapshots.md`

---

## S4-T5 · Convergence and ± error

**What and why.** Compare 10,000 vs 100,000 simulated years on reference cases. Show "₹12.4 lakh ± 0.2 lakh", so nobody reads false precision into the number. A notebook with the charts is saved as evidence.

**Your check:** open `docs/evidence/S4/S4-T5-convergence.ipynb` and see the curves flatten.

**Understand it**
- Why is "₹12,43,817" misleading, and "₹12.4 lakh ± 0.2" honest?

**Evidence:** `docs/evidence/S4/S4-T5-convergence.ipynb`

---

## S4-T6 · Sensitivity analysis (tornado chart)

**What and why.** Nudge each input up and down and see how much the result moves. The biggest movers go on top, which looks like a tornado. It tells the customer **which guess matters most**, so they know where better data is worth the effort.

**Your check:** the tornado chart appears on every assessment.

**Understand it**
- If "loss estimate high" is the top bar, what should the customer do?

**Evidence:** `docs/evidence/S4/S4-T6-sensitivity.md` (with screenshot)

---

## S4-T7 · "Explain this number" panel

**What and why.** Click **any** ₹ figure → a panel shows inputs → formula → result, plus data dates and assumptions. This is CRQ's promise #3 from the plan: "every ₹ number can be explained".

**Your check:** click every number on the dashboard; each one opens an explanation.

**Understand it**
- Why does explainability matter more for a risk tool than for, say, a weather app?

**Evidence:** `docs/evidence/S4/S4-T7-explain.md` (with screenshots)

---

## Gate G4: Stage 4 is complete when ALL are true

- [ ] Hand-checked reference cases match the engine
- [ ] No negative or NaN results (property tests still pass)
- [ ] Every number on the dashboard is explainable
- [ ] Scenarios and controls work, with labelled defaults
- [ ] Same inputs give the same snapshot; old snapshots never change
- [ ] The app still starts on 127.0.0.1:8002; everything merged through PRs

Then update `docs/methodology.md` to v3 (λ rule, scenarios, controls), and say **"Stage 4 done, please verify"**.

## What you can say in interviews after Stage 4

- "I made every risk figure explainable: inputs, formula, data dates and assumptions are one click away."
- "I added convergence checks and Monte Carlo error bars, so we never show false precision."
- "I used sensitivity analysis to show customers which estimate matters most."
