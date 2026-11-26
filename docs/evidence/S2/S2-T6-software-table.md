# S2-T6 evidence: software table with catalogue (S2-T3 v2)

**Date:** 26 November 2026 · **Branch:** `s2-t6-software-table`

## What was built

A new **"Software on your assets"** table in the Inventory card: one row per program on one asset.

| Column | What it shows |
|---|---|
| Asset | which asset the program is installed on |
| Vendor | the company that makes it |
| Software | the program; a yellow **not in list** tag when it was typed by hand |
| Version | the version, or **I don't know** / **missing** in amber (a warning, never an error) |
| Data source | `imported`, `manual` or `self-reported`, per row |
| Actions | Edit · Delete |

- **Search box and asset filter** keep the table usable with 100+ rows.
- **"+ Add software"** adds an empty row in place, **"+ Add another"** adds more, and **"Save all"** saves them together, all or nothing.
- **Software box:** typing "tal" suggests *TallyPrime* and *Tally.ERP 9* (a native `<datalist>`, no outside library). Picking one fills in the company.
- **Version box:** suggests that product's known versions, but always starts **empty**. The owner must type or pick a version, or tick **"I don't know my version"**. Saving without a choice gives a clear error.
- **Manual entry:** any name that isn't in the list can be typed. It is saved and tagged *not in list*.
- **Edit** opens the row in place. **Delete** asks first and removes the program from that asset only.
- Every change fires `crq:inventory-changed`, so the asset table, risk figures and quality panel update at once.

### Backend (B1–B5)

| # | Change | Where |
|---|---|---|
| B1 | Migration **0005**: `asset_software` gets `source`, `version_status` (`known` / `owner_unknown` / `missing`) and `in_catalogue`. Existing links copy their asset's source; a blank version becomes `missing` (old data never recorded "I don't know", so nothing is guessed). The downgrade drops the columns. | `migrations/versions/0005_software_link_details.py` |
| B2 | Software-row API: `GET /api/inventory/software?q=&asset_id=`, `POST` (many rows, all or nothing), `PUT` and `DELETE /api/inventory/software/{asset_id}/{software_id}`. Uses the same `validate_software` as the CSV import. **Edit moves this asset's link** to the right software row, so a shared row (and other assets) is never changed. | `app/inventory/software_rows.py`, `app/api/inventory.py` |
| B3 | Catalogue API: `GET /api/inventory/catalogue?q=tal` (up to 10 matches, including software already in the customer's inventory) and `GET /api/inventory/catalogue/{id}/versions` | `app/inventory/catalogue.py` |
| B4 | Questionnaire: "Tally.ERP 9 (older)" no longer saves the assumed version `6.6`; it saves no version. "I don't know" answers are stored as `owner_unknown`. | `app/inventory/questionnaire.py` |
| B5 | Quality panel: counts "I don't know" versions, versions left blank, and programs not in the list (with names) | `app/inventory/quality.py` |

### The catalogue (Option A)

`app/inventory/catalogue.json`: **115 products** common in Indian small businesses: Tally, BUSY, Marg, Zoho, Windows, Office / 365, WordPress, AnyDesk, TeamViewer, Quick Heal, K7, Seqrite, Chrome, Firefox, MySQL, SQL Server, PostgreSQL, Apache, nginx, PHP and more. It works fully offline. Each product has:
- `vendor`, `product` and `aliases` (other names people type, e.g. "Tally", "MS Office"),
- `versions`: known real releases only, as **suggestions**. The list is empty when the product updates itself (Chrome, Firefox) or no version list was certain,
- `cpe`: the NVD product name (CPE 2.3 prefix, e.g. `cpe:2.3:a:wordpress:wordpress`), or `null` when it wasn't certain or NVD doesn't list the product (Tally, BUSY, Marg, Quick Heal, K7, Zoho cloud apps …). **Nothing was guessed.** CRQ doesn't use this field yet; Stage 3 (S3-T5) will use it for CVE matching.

## Checks

```
.venv/bin/python -m pytest -v -k "software_table or catalogue"   → 12 passed
.venv/bin/python -m pytest -v -k browser                         → 4 passed
.venv/bin/python -m pytest -q                                    → 129 passed
```

New tests:
- `tests/test_software_table.py` (10): catalogue file format and CPE shape, search and versions, alias matching, the one-row-per-link list, all-or-nothing add, the shared rules (unknown asset, missing product, too long, duplicates, version *and* "I don't know" together), edit moves the link and leaves the shared row alone, delete from one asset only, the questionnaire never assumes a version, and the quality counts.
- `tests/test_migrations.py` (+2): migration 0005 backfill, and its downgrade/upgrade.
- `tests/test_browser.py` (+2, Playwright): adds TallyPrime from the suggestions (company filled in, version box empty, "4.1" offered), Windows with "I don't know my version", and a hand-typed "Billing Pro"; saves all three; edits TallyPrime to 5.0; deletes Billing Pro; checks the quality panel counts the unknown version. A second test checks that a row without a version choice is refused.

## Screenshot

![Software table](S2-T6-software-table.png)

*Temporary test database. One "I don't know" row has been saved, and a new TallyPrime row is being added (company filled in, version still empty).*

**Why a pre-filled "latest version" is dangerous in a risk tool:** if CRQ filled in the newest version, old and unpatched software would look patched, and its CVEs would disappear from the risk figure. An honest "I don't know" keeps the gap visible in the quality panel instead.
