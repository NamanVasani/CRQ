# S1-T13 evidence: methodology document v2

**Date:** 23 November 2026 · **Branch:** `s1-t13-methodology` · **PR:** #14
**Status:** draft written; **waiting for Naman's review** (the task is done only after the review)

## What was written

`docs/methodology.md`: a 5-minute summary, then the 7 sections from the Stage 1 guide (what CRQ estimates and
what it does not; inputs; step-by-step maths; results with a worked example; why P95 values cannot be added;
12 limits and assumptions with the plan for each; what changed from the demo, R01–R11), a glossary, and a
review section with one open decision and 5 interview questions. `ARCHITECTURE.md` links to it.

## How the content was checked

| Check | Result |
|---|---|
| Worked example computed by the real engine (`simulate_annual_losses`, `quantify_risk`) on a copy of the real database, not typed by hand | Partner File Exchange: TEF 4.5, vulnerability 0.95, LEF 4.275, severity scale 1.24, ALE $7,687,256, P50 $6,959,329, P95 $16,053,296 |
| ALE against the formula LEF × PERT average cost | $7,673,197 vs $7,687,256 simulated: 0.2% apart (normal random variation) |
| Share of years with no attack | Simulated 1.38%; theory e^(−4.275) = 1.39% |
| Every formula and constant compared with `app/risk/engine.py` | Tier bases, ×1.5, ×2.5, 1%–95% limits, severity scale, PERT ranges, Poisson count, seeding |
| Every "plan" statement compared with `PRODUCT_PLAN.md` | One claim corrected before the PR (cost ranges belong to Stage 4, not Stage 2) |
| Section 5 numbers | 10-shop example from the S1-T4 test; $42.9M vs $31.2M from S1-T7 evidence |

## Naman's review notes

*(to be filled in during the review)*

- Open decision: CVSS source, NVD's own score (current) or the highest listed.

## Tools used

| Tool | What it is | How it was used here |
|---|---|---|
| CRQ's own risk engine | `app/risk/engine.py` | Produced every number in the worked example |
| NumPy | Maths library | Checked the "no attack" share against theory |
| Markdown | Simple text formatting that GitHub displays nicely | The document |
| Git + GitHub CLI (`gh`) | Change tracking + GitHub from the terminal | Branch, commit, PR #14, check, merge |

## Review note: CVSS decision (2026-11-25)

Naman chose **option A: keep NVD's own (Primary) CVSS score**. Reason, in plain words: NVD is the official,
neutral reviewer, so every CVE follows the same rule. The money effect is small (Citrix Bleed: multiplier
1.22 with 9.4 vs 1.125 with 7.5, about 8% less), and actively attacked weaknesses already get the KEV ×2.5 boost.
No code change was needed, because this is how CRQ already works (S1-T8).
