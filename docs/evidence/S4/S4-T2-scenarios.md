# S4-T2 evidence: non-CVE scenarios

**Date:** 27 November 2026 · **Branch:** `s4-t2-scenarios`

## What was built

- **`app/risk/scenarios.py`** (version `scenarios-v1`): five scenarios, each with a yearly rate λ and a ₹ loss range per incident:

| Scenario | λ per year | Loss per incident (low · likely · high) | Expected per year (10,000 years) |
|---|---|---|---|
| Phishing | 0.6 | ₹50,000 · ₹2,00,000 · ₹10,00,000 | ₹1,81,033 |
| Ransomware | 0.1 | ₹2,00,000 · ₹10,00,000 · ₹50,00,000 | ₹1,52,972 |
| Stolen password | 0.3 | ₹50,000 · ₹3,00,000 · ₹15,00,000 | ₹1,38,322 |
| Misconfiguration | 0.2 | ₹25,000 · ₹2,00,000 · ₹10,00,000 | ₹62,719 |
| Supplier breach | 0.1 | ₹50,000 · ₹3,00,000 · ₹20,00,000 | ₹59,434 |

- **Every default is labelled** with the same honest source line: *"CRQ starter default for a small Indian company: a rough guess guided by public breach reports (e.g. Verizon DBIR), not a figure quoted from them. Change it if you know better."* CRQ does not pretend these numbers come from a report.
- **Simulation:** yearly loss = Poisson(λ) incidents × PERT(low, likely, high) per incident, 10,000 years, seed made from the inputs (same inputs → same result).
- **Shown separately from CVE risk:** the dashboard's CVE totals are unchanged; a new card **"Risks that are not software bugs"** lists the five, with a **Default** / **Your values** badge.
- **User override:** migration **0010** adds a `risk_settings` table (empty = defaults; working downgrade). API: `GET /api/risk/scenarios`, `PUT /api/risk/scenarios/{key}` (any of `lambda`, `loss_low`, `loss_likely`, `loss_high`; checked: numbers ≥ 0, λ ≤ 365, low ≤ likely ≤ high), `DELETE` = back to defaults. The card has an **Edit** button with the same.

## Hand check

Expected loss = λ × average incident cost, and the PERT average is (low + 4 × likely + high) / 6.
Phishing: 0.6 × (50,000 + 4 × 2,00,000 + 10,00,000) / 6 = **₹1,85,000**; the engine gives ₹1,81,033 with 10,000 years (within 3% with 200,000 years for all five: `test_scenarios_match_a_hand_check`). The small gap is random wobble; S4-T5 measures it and shows it as ±.

## Screenshot

![The scenarios card](S4-T2-scenarios.png)

## Checks

```
.venv/bin/python -m pytest -v -k scenarios   → 8 passed (6 in tests/test_scenarios.py, the browser edit test, migration 0010)
.venv/bin/python -m pytest -q                → 269 passed
```

## Understand it: why might phishing cost a small company more than any single CVE?

A CVE needs a specific old program, reachable by the attacker. Phishing only needs one tired employee and an email, and attackers can try every week for almost nothing. So it happens far more often (λ 0.6 vs. well under 0.1 for most single CVEs), and frequency × cost wins.

## Waiting for Naman

- Look at the five defaults and change any you know better for your company (Edit button, or tell me). They are guesses, clearly labelled as guesses.
