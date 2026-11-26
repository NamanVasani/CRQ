# S2-T1 evidence: new inventory tables (migration 0004)

**Date:** 26 November 2026 · **Branch:** `s2-t1-inventory-tables`

## Decision: dollars to rupees

The old loss was one US-dollar number per asset (`business_impact_usd`). The migration turns it into a ₹ range:

| Item | Choice | Why |
|---|---|---|
| Exchange rate | **₹93.35 per US$**, RBI reference rate of **19 Nov 2026** (latest published when this was built) | An official, dated number. It is fixed inside migration 0004, so the migration always gives the same result. |
| Range | low = **0.25×**, likely = **1×**, high = **2.5×** the converted amount | The risk maths already used exactly these multipliers, so every result is the old result × 93.35. Nothing jumps except the currency. |

Suggested by Claude in the S2-T1 plan (STAGE2_GUIDE "Decision for you"). Naman can change it: new assets get their own ₹ range anyway, and the rate only affects the 11 old Evergreen assets.

## What changed

| File | Change |
|---|---|
| `migrations/versions/0004_inventory_tables.py` | New tables `software` and `asset_software`. New asset columns: `owner`, `loss_low_inr`, `loss_likely_inr`, `loss_high_inr` and `source`. Copies every old asset across, then drops `business_impact_usd` and `software_stack`. `downgrade()` rebuilds them. |
| `app/db/models.py` | `Software` model, the `asset_software` link table, and `Asset.software`. `asset_cves` reads the software rows. |
| `app/inventory/store.py` | `get_or_create_software`: the same vendor + product + version is stored once. A blank version is saved as "not known". |
| `app/risk/engine.py` | PERT uses the asset's own ₹ range. No estimate at all gives zero loss. A broken range (low > likely, negative, NaN) is refused. Curve points are now `loss_inr`. |
| `assets.json`, `app/db/seed.py` | Seed data uses the new format (same conversion), so a fresh database equals a migrated one. |
| `app/services/assessment.py`, `app/demo/simulation.py` | Use the new fields. |
| `dashboard.js`, `index.html` | Money is shown in ₹ with Indian grouping (e.g. ₹5,42,36,350). |

## Checks

```
.venv/bin/python -m pytest -v -k "inventory or migration"   → 18 passed
.venv/bin/python -m pytest -q                               → 84 passed (was 73)
```

New tests:
- `test_migration_0004_*`: 11 old assets moved; $1,000 → ₹23,337.50 / ₹93,350 / ₹2,33,375; software shared by 11 assets stored once; blank version becomes "not known"; downgrade and upgrade round trip.
- `test_inventory_*`: seed, shared software, delete keeps shared software, ₹ scaling is exact, no estimate gives 0, broken ranges are rejected, dashboard fields.

## Migration on a copy of the real evergreen.db

The test ran on a copy in the scratchpad. The real file was not touched (its SHA-1 fingerprint is the same before and after).

```
before: 11 assets, total $58,10,000
after:  11 assets, total ₹54,23,63,500  (÷ 93.35 = $58,10,000 exactly)
software rows: 12 · links: 12 · revision: 0004
```

## Answers to "Understand it"

- **Software in its own table:** "Tomcat 9.0.80 on 3 servers" is one row with 3 links. When Stage 3 finds a new CVE for it, all 3 servers are affected at once, with no copy-paste text to keep in sync.
- **A range instead of one number:** nobody knows the exact loss of an incident. "₹2L to ₹20L, most likely ₹5L" is honest, and the Monte Carlo maths uses all three numbers.
