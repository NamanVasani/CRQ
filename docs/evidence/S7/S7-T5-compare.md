# S7-T5 evidence: compare assessments

**Date:** 28 November 2026 · **Branch:** `s7-t5-compare`

## What was built

- **"This month vs last month"**: `GET /api/assessments/compare?old=1&new=2` (`app/risk/compare.py`).
  It reads only the two **frozen snapshots** (never live data), so the answer never changes later.
  - ₹ expected loss per year per asset in each snapshot and the **₹ change**, biggest change first;
    assets only in one snapshot are marked **added** / **removed**;
  - **why** each asset changed, from the stored inputs: new or fixed CVEs, label changes, loss estimate,
    criticality, internet exposure, λ override, threat data (EPSS / CVSS / KEV), protections;
  - CVE total, other risks and each scenario before → after;
  - notes when the seed, number of simulated years or model version differ (then part of the change
    is random wobble or a rule change), or when nothing changed at all;
  - both snapshots must belong to the user's organisation (otherwise 404).
- **UI**: "Compare two snapshots" in the Assessment history card (newest vs the one before by
  default): headline, CVE / other split, a table with ₹ change per asset (up in red, down in green)
  and the reasons.
- **"Before vs after the fix plan"**: the Budget planner (S7-T3) shows before → after per asset with the
  same random numbers, and the report includes it.

## Real run (demo data, temporary database, fixed test threat data)

Snapshot 1, then: "patching" and "MFA" answered yes, the Sales CRM removed, snapshot 2.

```
Expected loss per year down: ₹20,39,615 → ₹11,84,859 (−₹8,54,756)
CVE change -717302.74 · other risks change -137453.14
  Partner File Exchange             536,736 →    267,941    -268,795  in both  your protections changed: CVE λ × 1 → × 0.5
  Logistics Customer Portal         402,989 →    200,928    -202,061  in both  your protections changed: CVE λ × 1 → × 0.5
  Remote Access Gateway             313,125 →    155,603    -157,522  in both  your protections changed: CVE λ × 1 → × 0.5
  Corporate Email                   109,431 →     61,584     -47,847  in both  your protections changed: CVE λ × 1 → × 0.5
  Engineering Knowledge Base         53,145 →     25,648     -27,497  in both  your protections changed: CVE λ × 1 → × 0.5
  Shipment Production Database       19,983 →     10,374      -9,609  in both  your protections changed: CVE λ × 1 → × 0.5
  Customer Document Archive           4,386 →      2,203      -2,183  in both  your protections changed: CVE λ × 1 → × 0.5
  Billing Payment Gateway             2,055 →        913      -1,141  in both  your protections changed: CVE λ × 1 → × 0.5
  Legacy Finance File Server            719 →        296        -423  in both  your protections changed: CVE λ × 1 → × 0.5
  Employee Laptop Fleet                 330 →        165        -165  in both  your protections changed: CVE λ × 1 → × 0.5
  Sales CRM                              59 →          0         -59  removed  asset removed
 - Your protections (controls) changed between the two snapshots; they change every asset's CVE risk.
sum of asset + scenario changes -854755.88 = total change -854755.88
```

Every rupee of the change is accounted for: asset changes + scenario changes = the total change.

## Tests (`tests/test_compare.py`, 4 tests, + 1 browser test)

- same inputs → every change ₹0 and "identical";
- loss estimate raised + MFA: the asset's change equals the two snapshots' own figures, the reason
  says "loss likely", MFA lowers the stolen-password scenario, changes add up to the total;
- patching: "your protections changed: CVE λ × 1 → × 0.5";
- removed / added assets, and a different seed is flagged as random wobble;
- another org's snapshot → 404; comparing never changes a frozen snapshot;
- browser: save, tick patching, save, Compare → "down", 11 rows with ₹ change, notes.

## Your check (Naman) ⏳ waiting for you

The comparison view shows the ₹ change for each asset (Assessment history → Compare).

**Understand it:** why do managers love "before vs after"?
(It turns security spending into a visible result: "we spent ₹1.8 lakh and our expected yearly loss
fell by ₹8.5 lakh". A clear change in ₹, asset by asset, is easy to explain to a boss, a board or
an auditor, and shows which actions worked.)
