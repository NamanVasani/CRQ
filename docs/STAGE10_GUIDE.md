# Stage 10 guide: launch and validation

**Goal:** prove that **real people need CRQ**. This turns a project into a product, and makes your CV stand out.
**Time:** ongoing (start with about 4–6 weeks).
**Starts after:** Gate G9 (packaging, CI and public demo).

## Why this stage matters

Many good projects fail because nobody wanted them. This stage is about **people, not code**:
talk to possible customers, let a few use CRQ for real, fix what hurts them, and decide honestly what's next.

Even if nobody pays, "I interviewed 10 IT auditors and changed my product based on what they said" is a story very few students can tell.

> **Analogy:** before opening a restaurant, you cook for 10 people, watch their faces and change the menu.
> Only then do you print the price list.

## How we work in this stage

**You lead; Claude supports.**

| Who | Does what |
|---|---|
| **You** | Find and talk to people, run pilots, post on LinkedIn, make the final decision |
| **Claude** | Writes interview questions, summarises notes, fixes the problems pilots find (code tasks still use PRs) |

## Golden rules for this stage

1. **Listen more than you pitch.** Ask about their problem before showing CRQ.
2. **Protect pilot data.** Prefer anonymised data; real data stays on **their** machine or in their org only.
3. **Write everything down** in `docs/research/` (no personal phone numbers or emails in Git).
4. **Fix the top problems, not every idea.**
5. **Payment only if someone wants to pay.** No payment setup "just in case".

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S10-T1 | Interview 10 people | **You** · Claude prepares questions | ✅ script + notes template ready (⏳ your 10 interviews: `docs/research/interviews.md`) |
| S10-T2 | 2–3 pilot users | **You** · Claude supports setup | ✅ pilot guide, feedback form and CSV anonymiser ready (⏳ your 2–3 pilots: `docs/research/pilots.md`) |
| S10-T3 | Fix the top 5 pilot problems | Claude builds · you check (PRs) | ⛔ blocked: no pilot problems yet (issue template + ranking rule ready; ⏳ pilots first) |
| S10-T4 | 3 LinkedIn posts | **You** · Claude helps draft | ✅ 3 drafts ready (⏳ you post them: `docs/research/linkedin_drafts.md`) |
| S10-T5 | Payment decision | **You decide** | ✅ options and evidence table ready (⏳ your decision: `docs/research/decision.md`; no payment set up) |

## New words in this stage

| Word | Meaning |
|---|---|
| **Customer interview** | A conversation to learn someone's problem, not to sell |
| **Pilot** | A real user trying the product for a short time, with your support |
| **Validation** | Evidence that people really need the product |
| **Willingness to pay** | Whether, and how much, someone would pay |
| **Anonymised data** | Data with names and identifying details removed |
| **Razorpay** | An Indian payment service; ₹0 setup, a small % fee per payment |

---

## S10-T1 · Interview 10 people

**Who:** CAs, IT auditors, and IT heads of small companies.
**Ask about:** their pain ("how do you decide what to fix first?"), their current method (Excel? gut feeling?), and whether they would pay.

**Your check:** notes for all 10 are in `docs/research/` (names replaced by roles, e.g. "CA, Ahmedabad, 15 clients").

**Understand it**
- Why ask about their *current method* before showing CRQ?

**Evidence:** `docs/research/interviews.md`

---

## S10-T2 · 2–3 pilot users

**What and why.** 2–3 people run CRQ on their own (or anonymised) data, produce one report each and give feedback.

**Your check:** each pilot has a report and written feedback.

**Understand it**
- What's the difference between "they said it's nice" and "they used it twice"?

**Evidence:** `docs/research/pilots.md`

---

## S10-T3 · Fix the top problems

**What and why.** Rank all pilot problems by how much they hurt and how often they appear. Fix the **top 5**, each as its own branch and PR.

**Your check:** the top 5 are closed and pilots confirm the fixes.

**Understand it**
- Why fix 5 problems well instead of 20 badly?

**Evidence:** `docs/evidence/S10/S10-T3-fixes.md`

---

## S10-T4 · 3 LinkedIn posts

1. The EDA findings (Stage 5)
2. The ML model vs EPSS (Stage 6)
3. The CRQ launch (demo link)

**Your check:** all three are posted.

**Understand it**
- Which post will interest recruiters most, and which will interest customers?

**Evidence:** `docs/evidence/S10/S10-T4-posts.md` (links)

---

## S10-T5 · Payment decision

**What and why.** Only if a pilot wants to pay: set up Razorpay (₹0 setup, a % fee per payment). Otherwise, record the decision (keep it free / open source / look for a job using CRQ as the portfolio / continue later).

**Your check:** the decision and its reasons are written down.

**Understand it**
- What evidence would make you confident enough to charge money?

**Evidence:** `docs/research/decision.md`

---

## Gate G10: Stage 10 is complete when ALL are true

- [ ] At least **2 real users** have used CRQ
- [ ] Feedback from interviews and pilots is recorded
- [ ] The top problems are fixed
- [ ] The next-step decision is made and written down

This is the end of the plan. Say **"Stage 10 done"**, and we review the whole journey together.

## What you can say in interviews after Stage 10

- "I interviewed 10 potential users, ran pilots with real organisations, and changed the product based on their feedback."
- "I took CRQ from a buggy demo to a launched, tested, explainable product at ₹0 cost."
