# S2-T2 evidence: CSV import with a template

**Date:** 26 November 2026 · **Branch:** `s2-t2-csv-import`

## How it works

- **Template:** `GET /api/inventory/template.csv` (the dashboard's Inventory card has a "Download the template" link).
- **Rows:** one row is one asset plus one program on it. An asset with 3 programs takes 3 rows with the same asset details. An asset with no software takes one row with the software columns left empty.
- **Columns:** `asset_name, asset_type, criticality, internet_facing, owner, loss_low_inr, loss_likely_inr, loss_high_inr, vendor, product, version`.
- **Amounts:** written as `500000`, `5,00,000` or `₹5,00,000`.
- **Upload:** `POST /api/inventory/import?filename=….csv`, which sends the file as the request body. Risk is recalculated straight away from the threat data already stored.

| Kind | Examples |
|---|---|
| **ERROR** (nothing saved) | missing name, type, criticality or yes/no · amount not a number or negative · low > high · likely outside low–high · only some of the 3 amounts given · duplicate row · same asset with different details · asset already in the inventory · control characters · text over 200 characters |
| **WARNING** (saved) | version missing · no loss estimate (risk counts ₹0 until added) · asset with no software · unknown column ignored |
| **File refused** | not `.csv` (415) · over 1 MB (413, stops reading at the limit) · over 5,000 rows · not UTF-8 · empty · header missing required columns · more cells than columns |

Formula-like cells (`=HYPERLINK(…)`) are stored as plain text and never run. Making them harmless on export is S7-T6.

All rules live in `app/inventory/validation.py`, which the S2-T3 screens reuse.

## Checks

```
.venv/bin/python -m pytest -v -k csv   → 14 passed
.venv/bin/python -m pytest -q          → 98 passed
```

## Real HTTP run

The app ran on a temporary database with a random free port (port 0). The real `evergreen.db` was not used.

```
upload template: 200 ok, imported_assets 2, imported_software 3
                 WARNING row 4: version of TallyPrime is missing (saved; its CVE matches will show as "unknown")
upload bad:      422, imported_assets 0
                 ERROR row 2: loss_likely (5,00,000) must be between loss_low and loss_high
                 ERROR row 3: loss_likely (5,00,000) must be between loss_low and loss_high
                 ERROR row 4: asset "Accounts PC" is already in the inventory
dashboard assets: 13
```

100 assets import in well under a second (`test_csv_100_assets_import_quickly`). That leaves plenty of room for the Gate G2 target: 100 assets in under 5 minutes, including filling in the template.

## Other changes

- `recalculate_risk()` recalculates every asset from stored threat data. It is now used after a refresh and after an import.
- Demo mode: assets added or removed during a demo session no longer break the simulated drift or events.

## Answers to "Understand it"

- **Reject the whole file:** a half-imported inventory is worse than none. The customer can't tell which rows are missing, and the risk total would quietly be too low.
- **Missing version is a warning:** many owners don't know versions. The asset still counts, and S2-T4 and S2-T5 help fill the gap.
- **Trusting uploaded text:** impossible numbers would produce nonsense ₹ results, and formula cells could run in Excel when exported. Huge files could also freeze the app.
