# S3-T5 evidence: name matcher

**Date:** 27 November 2026 · **Branch:** `s3-t5-name-matcher`

## What was built

`app/intel/names.py`: a rule-based matcher. `match(vendor, product)` returns the product (with its NVD name `cpe` and a `cloud` flag) or **None when not sure**.

1. **Clean the name:** lower case, punctuation to spaces, drop filler words ("software", "edition", "64-bit", "Ltd" …). `"Microsoft® Excel (64-bit) Edition"` → `"microsoft excel"`.
2. **Look it up** in a name list built from the S2-T6 catalogue (115 products) plus `app/intel/aliases.json`: each product's name, aliases, and "vendor + name".
3. **Try again** without a trailing year/version and without the vendor's name in front: `"Microsoft Excel 2019"` → `"excel"`.

`app/intel/aliases.json` adds 12 products not in the catalogue (the demo's MOVEit, NetScaler ADC, Confluence, Windows Server 2016/2019/2022, Windows 10/11, and the cloud services Stripe, Amazon S3, Salesforce), extra aliases for catalogue products ("MS Excel", "log4j-core", "Postgres" …) and which catalogue products are cloud services (Zoho Books, Microsoft 365, Razorpay …). CPEs were only filled in when certain, otherwise `null`.

**No guessing:**
- A name that fits two products ("Payment Gateway" = Razorpay, PayU or Paytm) → no match, unless the vendor settles it.
- A vendor that contradicts the name (vendor "Oracle", product "Microsoft Excel") → no match.
- No "closest spelling" guess: "Exel", "Postgress" → no match.

The daily refresh's "ranges" step now finds NVD names through this matcher, so the demo's MOVEit and NetScaler ADC get their ranges too.

**Which is worse, a wrong match or no match?** A wrong match: it shows another product's weaknesses (false alarm) or hides the real ones (false comfort), and looks confident. "No match" is shown honestly as "not checked".

## Hand-labelled set

`tests/fixtures/names_labelled.csv`: **51 rows**, each labelled by hand with the right product, or blank when there must be no match: spellings like "MS Excel", "Microsoft Excel 2019", "excel", "log4j-core", "Postgres", "Win10", "Tally ERP 9", the 11 demo assets' names, ambiguous and contradictory names, unknown products and an empty row. **51 / 51 correct.**

## Checks

```
.venv/bin/python -m pytest -v -k names   → 7 passed
.venv/bin/python -m pytest -q            → 217 passed
```
