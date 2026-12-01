# S10-T2 evidence: pilot kit

**Date:** 2 December 2026 · **Branch:** `s10-t2-pilots`

## What was built

- [`docs/research/pilot_guide.md`](../../research/pilot_guide.md): rules (their data stays with them, local AI only,
  no Sentry), a day-1 setup checklist, check-ins on day 3, 7 and 14, and an 8-question feedback form.
- [`docs/research/pilots.md`](../../research/pilots.md): 3 pilot slots and a problem table with a simple score
  (hurt × how often) that S10-T3 uses to pick the top 5.
- **CSV anonymiser** `app/inventory/anonymise.py`, run as
  `.venv/bin/python -m app.inventory.anonymise my_assets.csv shared.csv --key my_key.csv`:
  - asset names → "Asset 1", "Asset 2"…; owners → "Owner A", "Owner B"… (the same name always gets the same code);
  - software, type, criticality, internet-facing and ₹ loss numbers are **kept**, so CRQ's findings and ₹ numbers
    still make sense;
  - the code → real-name key goes into a **separate** file that stays with the pilot;
  - fully offline; no database, no network; refuses files over the 1 MB import limit.

## Tests

- `tests/test_anonymise.py` (7): names and owners replaced consistently; software and ₹ kept; empty owner stays empty
  and the S7-T6 formula escape is read; owner codes go past Z (AA); a non-inventory file is refused; **the anonymised
  file still imports cleanly into CRQ**; the command writes the shared file and the private key separately.
- `tests/test_research.py` (+1): the pilot guide uses the anonymiser and the local address; 3 pilot slots.

## Your part (waiting for Naman)

1. Ask the interview people who said "yes" to Q11 to be pilots. You need 2–3.
2. Run each pilot with `pilot_guide.md`. Fill in `pilots.md`, roles only.
3. Put every problem they find into the table in `pilots.md`.
