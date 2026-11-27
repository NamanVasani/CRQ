# S4-T6 evidence: sensitivity analysis (tornado chart)

**Date:** 27 November 2026 · **Branch:** `s4-t6-sensitivity`

## What was built

- **`app/risk/sensitivity.py`** (version `tornado-v1`): from a snapshot's stored inputs, each input group is moved to **× 0.5** and **× 1.5**, one at a time, and the **total** expected loss (CVE risk + other risks) is re-run with the same seed:
  - loss estimates of your assets (₹ if hit),
  - how often your assets are hit (λ, all assets),
  - EPSS of your CVEs,
  - each scenario's times per year, and its loss per incident,
  - each control you have in place: "if it were missing".
- Bars are sorted **biggest swing first** (the tornado shape). A bar smaller than the total's ± wobble is marked **"(noise)"**.
- **Part of every snapshot:** `save_snapshot` stores the tornado in the snapshot's results, so it is frozen with it and re-checked by `/verify`. It always uses at most 10,000 years, so a 100,000-year snapshot stays quick (about half a second).
- **Dashboard:** a new card **"Which guess matters most? (tornado chart)"** shows the newest snapshot's chart (Chart.js, served locally); the **Tornado** button in the history shows any older snapshot's chart.
- Scenario random numbers no longer depend on the ₹ amounts (the asset engine already worked this way), so a loss nudge keeps the same random years and its bar shows the pure effect: halving the phishing loss halves its ALE exactly (`test_sensitivity_linear_inputs_move_the_total_by_the_expected_amount`). The S4-T5 notebook was rebuilt for this (results still within ±).

## Screenshot (temporary test database, 11 demo assets, all defaults)

![Tornado chart](S4-T6-sensitivity.png)

Reading it: the top three bars (how often assets are hit, their loss estimates, EPSS) each move the total from about ₹13 lakh to ₹28 lakh. Every scenario moves it far less, so for this company **the asset-level guesses matter most**.

## Checks

```
.venv/bin/python -m pytest -v -k "sensitivity or tornado"   → 7 passed (6 in tests/test_sensitivity.py + browser test)
.venv/bin/python -m pytest -q                               → 303 passed
```

## Understand it: if "loss estimate high" is the top bar, what should the customer do?

Spend effort making the ₹ loss estimates better before anything else: ask finance what a day of downtime really costs, check contracts for penalties, look at past incidents. Improving a guess that sits at the bottom of the chart changes almost nothing; improving the top one changes the answer most.

## Waiting for Naman

- Save a snapshot on your real data (8002) and look at which bar is on top for Evergreen.
