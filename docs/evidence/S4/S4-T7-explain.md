# S4-T7 evidence: "Explain this number" panel

**Date:** 27 November 2026 · **Branch:** `s4-t7-explain`

## What was built

- **`app/risk/explain.py`:** for any ₹ figure, one explanation with **Result → Inputs (each with its source) → Formula → Calculation (step by step, with a hand check) → Data dates → Assumptions**. Plain Python reading the engine's own inputs; the AI never makes these numbers.
- **API:** `GET /api/risk/explain?kind=…&ref=…&field=…` (404 for anything unknown).

| Figure on the dashboard | kind · field |
|---|---|
| Expected loss per year, bad year, typical year (KPIs) | company · ale / p95 / p50 |
| Highest-risk asset, each asset's expected / year and bad year | asset · ale / p95 |
| Each asset's "loss if hit" in the inventory | asset · loss (your own input, says where it came from) |
| Each scenario's loss per incident, expected / year, bad year; the scenario total | scenario · loss / ale / p95; scenarios · ale |
| Each snapshot's total, CVE risk, other risks; the tornado chart's title | snapshot · total / cve / other / tornado |

- **Dashboard:** every ₹ figure is **dotted-underlined**; click it (or press Enter) and a side panel opens; Esc or Close shuts it. New file `static/js/explain.js`, no outside library.
- The engine's two remaining hidden constants are now named and shown: `SECONDARY_SHARE` (10% / 40% / 120%) and `severity_scale` (0.75 + highest CVSS / 20). Results are unchanged.

## Example (temporary test database)

```
## Logistics Customer Portal: expected loss per year = ₹4.0 lakh ± 0.1 lakh
Formula: Each simulated year: successful attacks ~ Poisson(λ); each attack costs primary (PERT of your loss
range × severity scale) + secondary (PERT of 10% / 40% / 120% of the scaled likely loss).
 - λ = 1.2 (critical) × 1.5 (internet-facing) × 0.20 (success chance from EPSS, heuristic) = 0.36 per year
 - severity scale = 0.75 + 7.5 / 20 = 1.125
 - average cost per attack = primary ₹7,67,950 + secondary ₹3,29,934 = ₹10,97,884
 - hand check: λ × average cost = 0.36 × ₹10,97,884 ≈ ₹3,95,238
 - simulation (average of 10,000 simulated years) = ₹4.0 lakh ± 0.1 lakh

## Phishing: expected loss per year = ₹1.86 lakh ± 0.06 lakh
 - λ used = 0.6 per year
 - loss per incident used = ₹50,000 · ₹2,00,000 · ₹10,00,000; average = (low + 4 × likely + high) / 6 = ₹3,08,333
 - hand check: λ × average = 0.6 × ₹3,08,333 ≈ ₹1,85,000
```

## Screenshots

![Company expected loss explained](S4-T7-explain-company.png)

![One asset's expected loss explained, with inputs and their sources](S4-T7-explain-asset.png)

## Checks

```
.venv/bin/python -m pytest -v -k explain   → 6 passed (5 in tests/test_explain.py + the browser test)
.venv/bin/python -m pytest -q              → 309 passed
```

The browser test (`test_browser_explain_every_number`) saves a snapshot, then (1) walks every visible piece of text on the page and fails if any ₹ figure is **not** clickable (it inspected more than 40 figures), and (2) clicks **every** clickable figure and checks the panel opens with a formula and no error.

## Understand it: why does explainability matter more for a risk tool than for a weather app?

A wrong forecast costs an umbrella. A risk number decides real money: what to buy, what to insure, what to tell the board. People must be able to check it, challenge a guess they disagree with, and show an auditor why they decided. A number nobody can explain can't be trusted with that.

## Waiting for Naman

- On your real data (8002, after restarting it yourself), click through the numbers and read a few explanations. Tell me any explanation that is unclear.
- Gate G4 needs your own checks (see STAGE4_GUIDE.md), then `docs/methodology.md` v3.
