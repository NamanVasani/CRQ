# S8-T4 evidence: number guard

**Date:** 29 November 2026 · **Branch:** `s8-t4-guard`

## What was built

`app/ai/guard.py` (replaces the strict first version from S8-T3). Code pulls every number out of the
AI's text and checks each one against the facts the AI was given. **One number that isn't there and the
whole text is rejected**; CRQ shows the template instead.

It understands every common way of writing a number, so correct Hindi or Gujarati text is not rejected:

| Written as | Read as |
|---|---|
| `12,40,000` (Indian) · `1,240,000` (international) · `12.4` | plain digits |
| `₹` · `Rs` · `Rs.` · `INR` before the number | money |
| `lakh` / `lac` / `L`, `crore` / `cr`, `thousand` / `K`, `million` / `mn` / `M` (after ₹) | × 1,00,000 · × 1,00,00,000 · × 1,000 · × 10,00,000 |
| `लाख`, `करोड़`, `हज़ार` (Hindi) · `લાખ`, `કરોડ`, `હજાર` (Gujarati), also with endings attached (`લાખનું`) | same sizes |
| `%`, `percent`, `per cent`, `प्रतिशत`, `ટકા` | percentage |
| Hindi digits `०–९`, Gujarati digits `૦–૯` | turned into 0–9 first |

**When is a number accepted?**
1. It is written exactly as in a fact: CVE numbers, versions (`2.14.1`), dates, "out of 10", "1 year in 20"; or
2. its value equals a fact's value **rounded to the precision the text shows**, and the kind matches.
   `₹12.4 lakh` shows steps of ₹10,000, so it fits a fact of ₹12,43,567 but not ₹12,56,000.
   `45%` fits an EPSS of 0.4523. ₹ amounts only match money facts; percentages only match probabilities.
3. Numbers written as words ("twelve lakh", "twice", "बारह लाख") are rejected: they can't be checked.

The explainer's facts now carry their kind (money, probability, plain). The prompt version was bumped,
so explanations rejected by the stricter S8-T3 guard are checked again with this one.

## Run (the guard on example sentences; facts: ₹12,43,567 a year, ₹1,33,32,398 bad year, EPSS 45.2%, CVSS 7.5)

```
ACCEPT | It could cost about ₹12.4 lakh a year. |
ACCEPT | It could cost ₹12,43,567 a year. |
ACCEPT | There is a 45% chance of attack. |
ACCEPT | इससे साल में लगभग ₹१२.४ लाख का नुकसान हो सकता है। |
ACCEPT | આનાથી ખરાબ વર્ષમાં ₹૧.૩ કરોડનું નુકસાન થઈ શકે છે. |
REJECT | It could cost ₹13 lakh a year. | number not in the input data: ₹13 lakh
REJECT | There is a 46% chance of attack. | number not in the input data: 46%
REJECT | इससे ₹१३ लाख का नुकसान हो सकता है। | number not in the input data: ₹13 लाख
REJECT | It could cost twelve lakh rupees. | number written in words (can't be checked): lakh; … twelve
REJECT | It is 3 times more likely to be attacked. | number not in the input data: 3
```

The three real gemma answers from S8-T3 (12–34 s each) also pass this guard: every number they use
(9.8, 80.9%, ₹1,33,32,398, 100.0%, ₹1,07,87,440, ₹77,09,485) is in their facts.

**Not done:** a real run where the local model was deliberately tempted to invent numbers (convert ₹ to
US dollars) could not finish: Ollama on this Mac stopped answering (even "Say OK" waited 2 minutes;
free memory was very low). I did not restart Ollama because other projects may use it. The tests below
cover the same case with fixed text.

## Tests (`tests/test_guard.py`, 34 tests, + 2 end-to-end explainer tests)

- 17 correct sentences accepted: Indian / international digits, lakh, L, Rs., crore, million, %, percent,
  versions, dates, Hindi and Gujarati digits and words, no numbers;
- 14 invented numbers rejected: ₹13 lakh, ₹12.5 lakh, ₹12.4 crore, ₹12,40,001, 46%, 7.5% (a real number
  but not a percentage), ₹45 (a percentage used as money), "3 times", Hindi / Gujarati amounts, words;
- **property tests (Hypothesis):** for 100 random ₹ amounts and every percentage 0–100, the text is
  accepted only when the amount IS a fact;
- end to end: a model answer with an invented Hindi amount (₹९९ लाख) never reaches the user; a correctly
  rounded real amount (₹x.x lakh) is accepted.

```
.venv/bin/python -m pytest -v -k guard   → 36 passed
```

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m pytest -v -k guard      # an invented number is rejected
```

**Understand it:** why can't we just "ask the AI nicely" not to invent numbers?
(A language model writes the most likely-sounding words; it has no built-in sense of "true". Instructions
make mistakes rarer, not impossible, and in a money tool one wrong ₹ figure is enough to mislead. Code
that checks every number never gets tired or persuaded.)
