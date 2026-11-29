# S8-T5 evidence: English, Hindi and Gujarati

**Date:** 29 November 2026 · **Branch:** `s8-t5-languages`

## What was built

- **Migration 0019** (working downgrade): `users.language` (`en`, `hi` or `gu`); everyone starts in English.
- **Each user chooses** their own language (any role): a "Language" menu in the "In plain words" panel
  (`PUT /api/ai/language`, written to the audit log). The report's "In plain words" section follows the reader.
- **Templates in all three languages** (`app/ai/explainer.py`, `WORDS`): the same fixed sentences, filled with
  the same real facts. Numbers stay as written (₹61,66,207 · 80.9%); "about ₹61.7 lakh" becomes
  "लगभग ₹61.7 लाख" / "આશરે ₹61.7 લાખ". "Version unknown" says CRQ can't treat it as safe, in every language.
- **The local AI** is asked to write simple everyday Hindi or Gujarati, keeping product names and CVE numbers
  in English letters. Its answer passes the same checks; the number guard (S8-T4) understands Hindi and
  Gujarati digits and words.
- **New check found while reviewing the samples:** the first Hindi and Gujarati samples wrote
  "₹X तक का नुकसान" / "₹X સુધીનું નુકસાન" ("a loss of **up to** ₹X"). The numbers were real, but the meaning
  was wrong: the expected loss is an average and the bad-year loss is a 1-in-20 year, not a maximum.
  So (1) the AI is now told this, and (2) any "up to ₹…" / "₹… तक" / "₹… સુધી" rejects the text in all
  three languages. After the change the AI writes "औसतन" / "સરેરાશ" (on average) and "20 में से 1 साल" /
  "20 માંથી 1 વર્ષ" (1 year in 20).

## Real run: 10 samples per language

All in **`docs/evidence/S8/S8-T5-samples.md`**, with an empty "Acceptable?" column for the reviewer.

| Language | Local AI texts | Rejected → template | Templates | Total |
|---|---|---|---|---|
| English | 5 (9–32 s each) | 0 | 5 | 10 |
| हिन्दी (Hindi) | 4 | 1 (said "up to") | 5 (+1 shown instead) | 10 |
| ગુજરાતી (Gujarati) | 5 | 0 | 5 | 10 |

Example (Gujarati, local AI):
> તમારા Logistics Customer Portal માં Apache Log4j 2.14.1 સોફ્ટવેરને કારણે CVE-2021-44228 નામની ગંભીર ખામી છે
> જેનો ઉપયોગ અત્યારે હેકર્સ કરી રહ્યા છે. … આના કારણે દર વર્ષે સરેરાશ ₹51,73,053 નું નુકસાન થઈ શકે છે અને
> 20 માંથી 1 વર્ષમાં ₹1,07,87,440 નું મોટું નુકસાન પણ થઈ શકે છે.

**My (non-native) notes for the reviewer** — not a verdict, only things to look at:
- the AI says "100.0%" when EPSS rounds to 100.0% (really 99.9x%): correct but may sound absolute;
- the AI mixes in English words (बिजनेस, हैकर्स, ચાન્સ): natural for many owners, but check;
- the templates use more formal words (प्रभावित, अपेक्षित): check they are understood;
- "एसेट" / "એસેટ" (asset) in the templates: maybe a plainer word is better.

## Tests (`tests/test_languages.py`, 21 tests, + 1 migration test)

- templates in 3 languages × 5 labels use the real EPSS, CVSS and ₹ figures **and pass the number guard**;
- "unknown" is never called safe in any language; lakh / crore / "not known" are translated;
- the AI is asked in Hindi and Hindi digits (२०.०%) are accepted; each language is cached separately;
- an invented Gujarati amount (₹૯૯ લાખ) is rejected; "up to ₹…" is rejected in all three languages;
- each user's choice is remembered and audited; a viewer sets their own; the report follows the reader;
  an unknown language is refused;
- migration 0019: existing users get English; the downgrade keeps the accounts.

## Your check (Naman, or a native speaker) ⏳ waiting for you

Open `docs/evidence/S8/S8-T5-samples.md`. For each of the 10 Hindi and 10 Gujarati samples write
`yes` / `no` and notes, then your overall verdict below. (English too, if you like.)
If wording should change, tell me which words: templates are in `WORDS` in `app/ai/explainer.py`.

**Verdict:** _waiting for review_

**Understand it:** why might a shop owner in Surat trust a Gujarati explanation more?
(People understand risk best in the language they think in. A clear sentence in Gujarati is read and
acted on; a technical English paragraph is skimmed or ignored. Trust also grows when a tool speaks to
you the way your own accountant would.)
