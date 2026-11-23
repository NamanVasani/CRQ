# S1-T6 evidence: remove duplicate CVEs (fixes R01)

**Date:** 23 November 2026 · **Branch:** `s1-t6-dedupe-cves` · **PR:** #7

## What changed

| File | Change |
|---|---|
| `app/db/models.py` | `asset_cves` returns each CVE **once, sorted**. Before: every listing, in stack order. |
| `app/services/assessment.py` | The dashboard's per-asset CVE list uses `asset_cves`, so the screen and the maths use the same list |
| `app/risk/engine.py` | Docstring updated |
| `tests/test_risk_properties.py` | The 2 `@xfail_r01` marks and their definition removed |
| `ARCHITECTURE.md`, `PRODUCT_PLAN.md`, `docs/STAGE1_GUIDE.md` | Documented; S1-T6 marked done; the guide's check command now `-k r01` |

**Why sorting too:** the Monte Carlo seed is built from the asset's CVE list. In stack order,
the same CVEs listed in a different order gave different numbers (S1-T4: ALE 1,163,561 vs
1,180,168). Sorted, the order cannot matter.

## Checks

| Check | Result |
|---|---|
| Full suite | **36 passed, 3 xfailed** (was 34 / 5) |
| `-k r01`, thorough profile (1,000 inputs each) | 2 passed |
| Example from S1-T4: one CVE (EPSS 0.5) listed twice | vulnerability 0.5 (was 0.75), the same result as listing it once |
| 66 risk results for the demo assets before and after | Fingerprint `be3755f0732a955d`, identical: every demo asset has at most one CVE, so no demo number changes |

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| Python `set` and `sorted` | A set keeps one copy of each item; `sorted` puts them in a fixed order | The deduplication |
| pytest + Hypothesis | Testing tools | The R01 rules, now passing (100 and 1,000 random inputs) |
| Scratch snapshot script | Fingerprints 66 risk results | Proved demo results did not change |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #7, check, merge |
