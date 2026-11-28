# S7-T6 evidence: CSV and JSON exports

**Date:** 28 November 2026 · **Branch:** `s7-t6-exports`

## What was built

- `GET /api/export/{findings|results|inventory}.{csv|json}` (any role, own organisation only;
  links in the Findings and Inventory cards). `app/services/exports.py`.
  - **findings**: every finding (incl. not affected) with its evidence and λ;
  - **results**: ₹ per asset (expected loss, ±, bad year, typical year, λ, CVEs, loss range), each
    scenario, and the two totals; the JSON adds the organisation, date, simulated years and feed dates;
  - **inventory**: exactly the import template's columns, so it loads straight back in.
- **CSV injection guard**: a text cell starting with `=`, `+`, `-`, `@`, tab or carriage return gets an
  apostrophe in front (`'=HYPERLINK(…)`), which spreadsheets show as plain text. Numbers stay numbers.
  The CSV import removes exactly that one apostrophe again, so an export re-imports to the original text.
- CSV files start with a UTF-8 marker (BOM) so Excel shows ₹ and Indian names correctly.

## Real run (demo data, temporary database)

A booby-trapped asset name and program, exported, then re-imported into an empty organisation:

```
asset_name,asset_type,criticality,internet_facing,owner,loss_low_inr,loss_likely_inr,loss_high_inr,vendor,product,version
"'=HYPERLINK(""http://evil.example"",""click me"")",server,high,no,,1000.0,2000.0,3000.0,,'=1+2,1
Billing Payment Gateway,payment gateway,critical,yes,,18203.25,72813.0,182032.5,,Stripe API,2024-04
"'=HYPERLINK(""http://evil.example"",""click me"")",server,high,no,,1000.0,2000.0,3000.0,,'=1+2,1
re-import into an empty org: {'ok': True, 'imported_assets': 12, 'imported_software': 13, 'errors': []}
name after re-import: =HYPERLINK("http://evil.example","click me")
kind,id,name,expected_loss_per_year_inr,plus_minus_inr,bad_year_p95_inr,typical_year_p50_inr,lambda_per_year,cves,loss_low_inr,loss_likely_inr,loss_high_inr
asset,EIS-MFT-01,Partner File Exchange,525681.45,18799.67,2286826.55,0.0,0.36,CVE-2023-34362,210037.5,840150.0,2100375.0
asset,EIS-WEB-01,Logistics Customer Portal,398404.28,13556.51,1666518.38,0.0,0.36,CVE-2021-44228,151693.75,606775.0,1516937.5
```

## Tests (`tests/test_exports.py`, 20 tests incl. 11 cell cases)

- `= + - @ tab CR` text → apostrophe; normal text, numbers (also negative), empty and yes/no unchanged;
- no cell of the exported inventory starts like a formula, yet re-importing gives the exact original
  name, type, owner, vendor, product and version;
- the whole inventory export re-imports into an empty org with **identical** assets and software;
- findings CSV and JSON match the findings API row by row;
- results CSV numbers equal the dashboard's ₹ exactly; JSON asset rows add up to the company total;
- another org's export contains none of this org's data; unknown export names → 404.

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m pytest -v -k export
```

**Understand it:** why does "your data is yours, export any time" build trust?
(A customer who can take all their data out, in normal formats, any day, isn't locked in. That makes
it safe to start using CRQ, and auditors and other tools can check the numbers independently.)
