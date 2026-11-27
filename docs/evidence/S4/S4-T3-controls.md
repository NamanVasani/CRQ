# S4-T3 evidence: controls questionnaire

**Date:** 27 November 2026 · **Branch:** `s4-t3-controls`

## What was built

- **`app/risk/controls.py`** (version `controls-v1`): five yes/no questions. Each "yes" multiplies the related risks by a **documented reduction factor** (× 0.3 = 70% lower). Each factor says what it lowers (how **often** = λ, or the **cost** per incident), **why**, and its source ("CRQ default, rule of thumb, not a measured figure").

| Control (question) | Lowers | Default factor | Why |
|---|---|---|---|
| MFA on email and remote access | stolen password: how often | × 0.3 | a stolen password alone is no longer enough |
| | phishing: how often | × 0.8 | phished passwords are less useful |
| Offline backups, restore tested in 6 months | ransomware: cost per incident | × 0.5 | restore instead of paying or rebuilding |
| EDR on all computers and servers | ransomware: how often | × 0.6 | many attacks stopped before files are locked |
| | CVE risk: how often | × 0.8 | some exploits detected and blocked |
| Critical patches within 30 days | CVE risk: how often | × 0.5 | shorter window for known weaknesses |
| Yearly staff training incl. practice phishing | phishing: how often | × 0.7 | trained staff report fake emails |

Misconfiguration and supplier breach are **not** lowered by any control yet, and the card says so.

- Two controls hitting the same risk **multiply** (EDR × patching on CVE risk = 0.8 × 0.5 = 0.4).
- **CVE risk:** the "CVE" factors join the λ rule of every asset, as a visible step: `λ = 1.2 (critical) × … × 0.5 (patching control)`. They also appear in each finding's λ sentence.
- **Scenarios:** each row lists the controls applied to it, e.g. "mfa: how often × 0.3 (…)".
- **User override:** every factor is editable (0 to 1); a changed one is marked "Your value", an empty box goes back to the default. Stored in `risk_settings` (no new migration). API: `GET /api/risk/controls`, `PUT /api/risk/controls` with `{"answers": {...}, "factors": {...}}`.
- The demo simulation uses the same controls, so demo numbers and company totals stay consistent.

## Hand check (also tests)

- MFA yes → stolen password λ = 0.3 × 0.3 = **0.09** per year ✔ (`test_controls_mfa_lowers_stolen_password_risk_and_shows_the_factor`); ransomware unchanged ✔.
- Backups yes → ransomware loss range ₹2L · ₹10L · ₹50L becomes **₹1L · ₹5L · ₹25L**, λ stays 0.1 ✔.
- Patching yes → every asset's λ halves; the portal's λ explanation shows "0.5 (patching control)" ✔.

## Screenshot

![Controls card with MFA ticked](S4-T3-controls.png)

## Checks

```
.venv/bin/python -m pytest -v -k controls   → 9 passed (8 in tests/test_controls.py + browser test: tick MFA → stolen password 0.3 → 0.09)
.venv/bin/python -m pytest -q               → 278 passed
```

## Understand it: why must the reduction factor be shown, not hidden?

Because it is a guess with a big effect: one tick can cut a risk by 70%. If it were hidden, a customer could tick "yes" and watch the number fall without knowing why or by how much, and nobody could challenge an unrealistic factor. Shown, it can be checked, argued with and changed.

## Waiting for Naman

- Answer the five questions for your own company on the dashboard (only you know the honest answers).
- Review the default factors; they are rules of thumb, not measurements.
