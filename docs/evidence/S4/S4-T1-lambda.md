# S4-T1 evidence: λ (yearly attack rate) rule v1

**Date:** 27 November 2026 · **Branch:** `s4-t1-lambda-rule`

## What was built

- **`app/risk/lambda_rule.py`** — the rule as code, version **`lambda-v1`**: base rate by criticality × internet ×1.5 × KEV ×2.5 × success chance from EPSS. Every factor carries its **source** (all are labelled "CRQ default" or "heuristic"; none claims to come from a report).
- **`docs/lambda_rule.md`** — the same rule as a document: formula, sources, the EPSS **30-day heuristic** warning, the worked example, and why it has a version.
- **Weight per finding label** (the decision Stage 3 left open): affected **1.0**, possibly affected **0.5**, hand-typed CVEs **1.0** (fallback kept, never ₹0 silently).
- **Engine:** `app/risk/engine.py` now takes λ from the rule. Assets whose inputs did not change keep exactly the same simulated years (their random seed is unchanged), so existing numbers stay identical; only assets with "possibly" findings or an override move.
- **Override:** migration **0009** adds `assets.lambda_override` and `lambda_override_reason` (empty = use the rule; working downgrade). API `PUT /api/risk/lambda/{asset_id}` (0–365, else 422; unknown asset 404; `null` clears it).
- **Explained everywhere:** `GET /api/risk/lambda-rule` (the rule), `GET /api/risk/lambda/{asset_id}` (each step with value and source), and each finding's evidence now has a line like:

```
Yearly rate λ (rule lambda-v1): λ = 3.6 because 1.2 (critical) × 1.5 (internet-facing) × 2.5 (KEV) × 0.80 (EPSS 0.80, heuristic)
```

## Hand-checked reference case

| Input | Value |
|---|---|
| critical base rate | 1.2 |
| internet-facing | × 1.5 |
| in KEV | × 2.5 |
| EPSS 0.80, affected (weight 1.0) | × 0.80 |
| **λ** | **3.6 per year** ✔ (test `test_lambda_reference_case_by_hand`) |

Same asset, "possibly affected" with EPSS 0.80 and not in KEV: 1.2 × 1.5 × (0.5 × 0.80) = **0.72** ✔ (`test_lambda_per_finding_sentence`).

## Checks

```
.venv/bin/python -m pytest -v -k lambda   → 13 passed (12 in tests/test_lambda.py + migration 0009)
.venv/bin/python -m pytest -q             → 261 passed (browser test also checks the λ line in the evidence panel)
```

## Understand it: why give the rule a version number?

Because the rule **will** change (Stage 6 adds an ML score). A number is only explainable if we know which rule made it. Frozen snapshots (S4-T4) store the rule version, so last month's report still says "made with lambda-v1" even after v2 exists.

## Waiting for Naman

- Restart CRQ on 8002 yourself when convenient (it runs migration 0009 on start; back up `evergreen.db` first as usual). Then click a finding: the evidence shows "Yearly rate λ … because …".
- Your call: is **0.5** the right weight for "possibly affected"? It is a choice, not a fact; it is one constant (`LABEL_WEIGHT`) and easy to change.
- Note: assets with "possibly affected" findings (e.g. Red Hat packages) will show a **lower ₹** than before, because those findings now count half.
