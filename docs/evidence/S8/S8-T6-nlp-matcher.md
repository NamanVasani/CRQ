# S8-T6 evidence: smarter name matching (NLP), optional

**Date:** 29 November 2026 · **Branch:** `s8-t6-nlp-matcher`

## What was built

- **Labelled set grown from 51 to 230 rows** (`tests/fixtures/names_labelled_full.csv`): the original 51 rows
  unchanged, plus 179 names typed the way customers type them: versions and editions ("Tally Prime 4.1"),
  typos ("Postgress", "Zoho Invoce", "Google Chorme"), joined or split words ("ZohoBooks", "Auto CAD"),
  extra words ("Chrome Browser"), generic words that are NOT a product ("Router", "Antivirus", "ERP"),
  look-alikes ("Excellent Invoicing", "Zoom Lens Control") and contradictions ("Oracle" + "Exchange Server").
  Labelled by me (Claude); please spot-check.
- **`app/intel/nlp_names.py`**: character 3-grams with TF-IDF and cosine similarity (plain Python, no new
  package). It ranks the catalogue's products with a confidence from 0 to 1, keeps only products whose vendor
  fits a typed vendor, and needs a clear lead over the runner-up.
- **`docs/compare_name_matchers.py`**: the comparison. Rows are split by a fixed fingerprint: thresholds
  are chosen on the "tune" half (no wrong match allowed there), and both matchers are scored on the
  **held-out** half.

## Comparison (recorded; `tests/test_nlp_matcher.py` re-runs it)

Correct = the right product, or no match when there is none. **Wrong = a different product** (the
dangerous mistake: false alarms or false comfort). Missed = no match although there was one.

| Rows | Matcher | Correct | Wrong | Missed | Accuracy |
|---|---|---|---|---|---|
| tune (120) | rule-based | 81 | 0 | 39 | 67.5% |
| tune (120) | rule + NLP | 113 | 0 | 7 | 94.2% |
| **held-out (110)** | **rule-based** | **71** | **0** | 39 | **64.5%** |
| **held-out (110)** | **rule + NLP** | **97** | **2** | 11 | **88.2%** |
| all (230) | rule-based | 152 | 0 | 78 | 66.1% |
| all (230) | rule + NLP | 210 | 2 | 18 | 91.3% |

Chosen thresholds: match at confidence ≥ 0.65 and ≥ 0.05 ahead of the runner-up; suggest at ≥ 0.40.
The 2 wrong matches on held-out rows: **"Router" → MikroTik RouterOS (0.82)** and **"Accounting Software" →
BUSY Accounting Software (0.78)**: generic words that look like one product's name.

## Decision

- **Automatic NLP matching is NOT kept.** It is much more accurate, but it made wrong matches that the
  rules never make, and CRQ's rule since S3-T5 is: a wrong match is worse than no match. So it does not
  clearly beat the rule-based matcher. The rule-based matcher stays the only matcher; no finding changes.
- **Kept as a suggestion only ("low confidence asks the user").** For software the rules don't recognise,
  the findings card now says e.g. *Postgress: not recognised … Did you mean "PostgreSQL"? (similar
  spelling, confidence 0.84; edit the name in the inventory to use it)*. On the held-out rows the rules
  missed, the suggestion was right for **37 of 39** names; for 11 of 13 names with no right answer a
  suggestion was shown, which the user simply ignores. Nothing changes until the user edits the name.
  When two products fit equally ("Payment Gateway") no suggestion is made.
- Honest note: a stricter threshold (≥ 0.85) would have had no wrong match on the held-out half, but
  choosing it after seeing those rows would be tuning on the test set, so it is not claimed.

This is your call to revisit later (e.g. with more labelled rows).

## Tests (`tests/test_nlp_matcher.py`, 5 tests)

- the set has ≥ 200 rows, no duplicates, and starts with the original 51 unchanged (whose S3-T5 test still
  requires the rules to be 100% right on them);
- the comparison reproduces the table above, the module uses the thresholds chosen on the tune half, and
  the decision follows (more accurate, but more wrong matches);
- no app code uses automatic NLP matching; the rule-based answers are unchanged;
- suggestions: "Postgress" → PostgreSQL, "Zoho Book" → Zoho Books; none for known names, equal ties,
  unrelated names or a vendor that doesn't fit;
- an asset with "Postgress" shows the suggestion in the findings API.

## Your check (Naman) ⏳ waiting for you

Read the comparison table and the decision above; spot-check the new labelled rows.

**Understand it:** why keep the simpler method if the fancy one isn't clearly better?
(The simple one is predictable, easy to explain, and has never made a wrong match on this data. A
"smarter" method that is right more often but sometimes confidently wrong is riskier in a money tool;
used as a suggestion, we get its help without that risk.)
