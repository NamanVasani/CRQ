# S10-T1 evidence: interview kit

**Date:** 2 December 2026 · **Branch:** `s10-t1-interviews`

## What was built

- [`docs/research/README.md`](../../research/README.md): privacy rules for this folder (roles only; no names, e-mails,
  phone numbers, company names or real data).
- [`docs/research/interview_questions.md`](../../research/interview_questions.md): a 20-minute script in 3 parts (their
  world → their current method → pain and money), asking about the past, with CRQ shown only at question 10, and a
  "strong vs weak signal" table.
- [`docs/research/interviews.md`](../../research/interviews.md): a summary table and 10 empty note slots.

## Tests

`tests/test_research.py` (5): the files exist; no e-mail addresses, Indian phone numbers or secrets in
`docs/research/` or `docs/evidence/S10/`; the checks really catch bad text; every local link works; 10 slots with
roles.

## Your part (waiting for Naman)

1. Find 10 people (CAs, IT auditors, IT heads of small companies). Ask friends, family and LinkedIn for introductions.
2. Run each interview with the script. Fill in one slot in `interviews.md` within an hour, roles only.
3. After all 10, fill in the summary table, and send Claude the file to summarise.
