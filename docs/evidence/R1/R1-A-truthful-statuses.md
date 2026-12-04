# R1-A: truthful software statuses (plain words)

**Problem (audit item B2):** My Business said "Up to date" whenever CRQ had *no findings*, even when it never
checked the program. Windows 10 (out of support since Oct 2025), WordPress with no version, Java 8 and FortiOS
7.0.12 (attacked in the wild) all showed "Up to date".

## What the owner sees now
| Status | When |
|---|---|
| **Checked – no known problems** (green) | product recognised, has an NVD name, CRQ has its affected-version data, version given, nothing matched. The only green. |
| **N problems found** (red) | affected / possibly affected weaknesses; "· N actively exploited" when in the CISA KEV list |
| **Out of support** (red) | past the maker's end-of-life date (`app/intel/eol_rules.json`) |
| **Version needed to check** (amber) | product known, no version; tells where to find it (e.g. "WordPress admin → Dashboard → Updates") |
| **Can't check automatically** (grey) | unknown or custom product (e.g. a custom HMS: "ask the vendor for their security-update policy…"), or no public vulnerability list (TallyPrime, Busy, Marg) |
| **Managed by provider** (blue) | cloud services: Microsoft 365, Gmail/Google Workspace, WhatsApp Business, Razorpay, Zoho… |
| **Checking…** / **Not checked yet** (grey) | NVD lookup queued / NVD unreachable and no saved copy (retried nightly) |

Each badge has one plain next step under it. Screenshot: `R1-A-business-statuses.png`.

## How it works
- `app/intel/software_status.py` decides the status per software row; the asset shows its worst one.
  `/api/inventory` now has `check` per asset; `/api/inventory/status` gives every row.
- **Checked at once on add/edit/import:** `recalculate_risk` calls `app/intel/lookup.prepare`, which loads the
  saved NVD copy from `data/feeds` (offline, fast). With no saved copy the product is queued for a background
  NVD download (never blocks saving; `CRQ_NVD_QUEUE=off` disables the thread). KEV is read from the saved copy.
- **End of life:** 81 rules (Windows 7/8/8.1/10/11 releases, Server 2008–2016, Office 2010–2021, Java 6/7/8, PHP 5.6–8.2,
  WordPress ≤4.6, Tally.ERP 9, FortiOS 6.0–7.2, Android 9–13, iOS 12–14, MySQL 5.6/5.7/8.0, Python 2.7–3.10, CentOS 7/8,
  Ubuntu 14.04–20.04). Dates checked on 2026-12-04 against endoflife.date and the vendor pages in each `source`.
  `estimate: true` where the vendor gives no firm date (Tally.ERP 9: Tally says it "keeps working" but gets no
  updates and TSS renewals stop 16 Aug 2026; Android; iOS).
- **Risk:** software past EOL multiplies the asset's attack rate by ×2 (`EOL_FACTOR`, docs/lambda_rule.md),
  shown as its own step in the λ explanation. Rule of thumb, below KEV's ×2.5.
- **For the Action Plan:** `GET /api/inventory/end-of-life` → items with `asset_id, asset_name, software, version,
  product, eol_date, state (ended|ends_soon), days, source, estimate, note`.
- Name matching: added Windows 7/8.1/Server 2008/2012 (R2), CentOS, WhatsApp Business, Gmail, Zoho (cloud), plus
  aliases (Any Desk, GSuite, M365/O365, Busy Accounting, Marg ERP).

## Personas
- **CA office (A):** Windows 10 → Out of support; WordPress (no version) → Version needed; TallyPrime → Can't check
  (keep TSS, install releases); Google Workspace → Managed by provider; AnyDesk with version → checked once NVD data
  is downloaded (Checking… / Not checked yet until then).
- **Clinic (B):** custom HMS → Can't check (ask vendor); Microsoft 365, WhatsApp Business, Razorpay → Managed by provider;
  FortiOS 7.0.12 → Out of support (7.0 ended 2025-09-30) and, with NVD data, "1 problem found · 1 actively exploited"
  (CVE-2024-21762); Windows 11 23H2 Home/Pro → Out of support (ended 2025-11-11).

## Tests
`tests/test_r1a_statuses.py` (unit + Hypothesis: "checked" only when truly checked; EOL branch never matches a longer
number) and `tests/test_r1a_ui.py` (Playwright, all badges). Full suite: 830 passed (after rebasing on R1-C), 0 skipped; ruff clean.

## Open questions for Naman
1. Exchange Server 2019 (demo data) is also past end of life (2025-10-14) but no rule was added, so the demo numbers
   stay as they are. Add it?
2. Is ×2 for out-of-support software the right size?
3. Java 8: counted as out of support (free business updates ended 2019); a business paying Oracle is still covered.
