# The λ rule (yearly attack rate) · version `lambda-v1`

**Code:** `app/risk/lambda_rule.py` · **Since:** S4-T1 (27 November 2026) · **Status:** heuristic (a written-down rule of thumb)

λ (lambda) = how many **successful attacks per year** CRQ expects on one asset. It drives how often a loss happens in the simulation.

## Formula

```
λ = base rate (criticality) × internet factor × KEV factor × success chance
success chance = 1 - Π(1 - weight × EPSS)   over the asset's counted CVEs, kept between 1% and 95%
```

| Input | Value | Source |
|---|---|---|
| Base rate (attack attempts per year) | critical 1.2 · high 0.6 · medium 0.2 | CRQ default, carried over from the original demo. **Not** from a published report. Override it if you know better. |
| Internet factor | ×1.5 if reachable from the internet | CRQ default, rule of thumb |
| KEV factor | ×2.5 if any counted CVE is in CISA KEV | CRQ default, rule of thumb |
| EPSS | per CVE, 0–1 | FIRST EPSS (downloaded daily) |
| Weight per finding | affected 1.0 · possibly affected 0.5 · hand-typed 1.0 | CRQ rule v1 (see below) |

### ⚠ Heuristic: EPSS is a 30-day chance

EPSS is the chance a CVE is exploited **in the next 30 days**, not per year. v1 does **not** convert it to a yearly number; it uses it as "how likely one attack attempt succeeds". This is labelled **"heuristic"** everywhere λ is shown (plan section 2.6).

### Why "possibly affected" counts half

A "possibly affected" finding means CRQ could not confirm the version (rough self-reported version, NVD "running on" condition, or a Red Hat package without advisories yet). Counting it fully would overstate the risk; ignoring it would hide real risk. v1 picks the middle: **weight 0.5**. Software CRQ can't check yet keeps its hand-typed CVEs at weight 1.0, so its risk never drops to ₹0 silently.

## Worked example (also a test: `test_lambda_reference_case_by_hand`)

Critical, internet-facing asset, one affected CVE in KEV with EPSS 0.80:

```
λ = 1.2 (critical) × 1.5 (internet-facing) × 2.5 (KEV) × 0.80 (success chance from EPSS, heuristic) = 3.6 per year
```

## Override

The customer knows their own history better than any rule. `PUT /api/risk/lambda/{asset_id}` with `{"value": 0.25, "reason": "two incidents in 8 years"}` replaces λ for that asset (0 to 365); `{"value": null}` goes back to the rule. The explanation then says "overridden by the user to 0.25 (reason)", and the rule's own value is still shown next to it.

## Why a version number?

When the rule changes (for example Stage 6 adds the ML score), old results must say which rule made them. Frozen assessments (S4-T4) store this version, so "risk last month vs now" never mixes two rules without saying so.
