# Stage 8 guide: alerts and AI explanations 🤖

**Goal:** CRQ becomes something people check **every week**, and it speaks **their language** (English, Hindi, Gujarati).
**Time:** about 2–3 weeks at 20 hours a week.
**Starts after:** Gate G7 (product features).

## Why this stage matters

A risk report read once a year gets forgotten. Stage 8 makes CRQ useful **every day**:
- when a weakness in **your** software starts being attacked, you get a Telegram or email alert,
- a small AI running **on your own computer** (Ollama, ₹0) explains each finding in 2–3 plain sentences,
- in Hindi or Gujarati too, for owners who prefer it.

But AI can **invent numbers**, which is dangerous in a money tool. So code checks every number the AI writes.

> **Analogy:** a smoke alarm, not a yearly fire inspection. And the alarm speaks your language.

## How we work in this stage

Same as before. For S8-T5 (languages), **you** or a native speaker review the Hindi and Gujarati samples.
**One task = one branch → one PR → check → merge → next task.** Short report after every task.

## Golden rules for this stage

1. **AI never invents numbers.** Every number in AI text must exist in the input data, or the text is rejected.
2. **The app works fully without AI.** If Ollama is off, CRQ uses fixed template sentences.
3. **AI runs locally** (Ollama): customer data never goes to an outside AI service, and costs ₹0.
   Alerts (S8-T2) **do** pass through Telegram or Brevo, so they carry only the minimum: CVE, asset name and a link, never full reports.
4. **No alert spam:** each alert is sent once; repeats are suppressed.
5. **Bot tokens and email keys live in `.env`**, never in Git.

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S8-T1 | Daily KEV diff → alerts | Claude builds · you check | ✅ built (⏳ your check) |
| S8-T2 | Telegram and email delivery | Claude builds · you check | ✅ built (⏳ your bot/Brevo keys + phone check) |
| S8-T3 | Ollama explainer (local AI) | Claude builds · you check | ✅ built (⏳ your check) |
| S8-T4 | Number guard (AI can't invent numbers) | Claude builds · you check | ✅ built (⏳ your check) |
| S8-T5 | English, Hindi, Gujarati | Claude builds · **native speaker reviews** | ✅ built (⏳ native-speaker review of the samples) |
| S8-T6 | Optional: smarter name matching (NLP) | Claude builds · you check | ✅ built: suggestions only (⏳ your check) |

## New words in this stage

| Word | Meaning |
|---|---|
| **Diff** | What changed between yesterday's and today's list |
| **Telegram bot** | A free automatic Telegram account that sends messages |
| **Brevo** | An email service with a free plan |
| **Ollama** | Free software that runs small AI models on your own Mac |
| **LLM** | Large language model, the kind of AI that writes text |
| **Hallucination** | When AI writes something confident but false |
| **Guard** | Code that checks AI output before showing it |
| **Template text** | A fixed sentence with blanks filled by code, always correct |
| **NLP / embeddings** | Ways to compare the *meaning* of names, not just the letters |

---

## S8-T1 · Daily KEV diff → alerts

**What and why.** Every day, compare the new KEV list with yesterday's. If a newly listed CVE matches any org's findings, create **one** alert for that org.

**Your check**
```sh
.venv/bin/python -m pytest -v -k kev_diff   # a new KEV entry → exactly one alert
```

**Understand it**
- Why alert on *KEV* changes rather than on every new CVE?

**Evidence:** `docs/evidence/S8/S8-T1-kev-diff.md`

---

## S8-T2 · Telegram and email delivery

**What and why.** Users choose their channel. Messages go through a Telegram bot or Brevo (free). Re-running never sends duplicates.

**Your check:** a test message arrives on your phone; running again sends nothing new.

**Understand it**
- Why are duplicate alerts harmful? (Hint: people start ignoring them.)

**Evidence:** `docs/evidence/S8/S8-T2-delivery.md` (screenshot, token hidden)

---

## S8-T3 · Ollama explainer

**What and why.** A small local model turns a finding plus its numbers into 2–3 plain sentences. Results are cached, so it's fast. With Ollama off, template text is used.

**Your check:** explanations appear in the UI and the report; stop Ollama and the app still works.

**Understand it**
- Why run the AI locally instead of using a big online AI?

**Evidence:** `docs/evidence/S8/S8-T3-explainer.md`

---

## S8-T4 · Number guard

**What and why.** Code pulls every number out of the AI's text and checks that each exists in the input data. If any is invented, the text is rejected and the template is used.

The guard must understand every way a number can be written: `12,40,000`, `12.4 lakh`, `₹12.4L`, `45%`, and Hindi/Gujarati digits (`१२` / `૧૨`). Otherwise it would wrongly reject correct Hindi or Gujarati text.

**Your check**
```sh
.venv/bin/python -m pytest -v -k guard      # an invented number is rejected
```

**Understand it**
- Why can't we just "ask the AI nicely" not to invent numbers?

**Evidence:** `docs/evidence/S8/S8-T4-guard.md`

---

## S8-T5 · English, Hindi and Gujarati

**What and why.** Each user picks a language. A native speaker reviews **10 samples per language** and marks them acceptable or not.

**Your check:** you (Gujarati/Hindi) review the samples and write your verdict.

**Understand it**
- Why might a shop owner in Surat trust a Gujarati explanation more?

**Evidence:** `docs/evidence/S8/S8-T5-languages.md` (with review notes)

---

## S8-T6 · Optional: smarter name matching (NLP)

**What and why.** Upgrade the Stage 3 name matcher: character n-grams or a small embedding model rank candidate products with a confidence score. Low confidence → ask the user. Kept **only if** it beats the rule-based matcher on the labelled set (grow it to 200 rows).

**Your check:** the comparison table (rule-based vs NLP) is recorded.

**Understand it**
- Why keep the simpler method if the fancy one isn't clearly better?

**Evidence:** `docs/evidence/S8/S8-T6-nlp-matcher.md`

---

## Gate G8: Stage 8 is complete when ALL are true

- [ ] Alerts are reliable: one per new match, no duplicates
- [ ] AI text never contains an invented number (the guard test passes)
- [ ] The app works fully with the AI switched off
- [ ] 3 languages are reviewed and acceptable
- [ ] No tokens or keys in Git; everything merged through PRs

Say **"Stage 8 done, please verify"**.

## What you can say in interviews after Stage 8

- "I added a local LLM explainer with a numeric guard that rejects any hallucinated figure, with a template fallback."
- "I built de-duplicated KEV-based alerting over Telegram and email."
- "I localised explanations into Hindi and Gujarati, reviewed by native speakers."
