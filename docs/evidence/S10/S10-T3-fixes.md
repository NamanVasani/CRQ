# S10-T3 evidence: fixing the top 5 pilot problems

**Date:** 2 December 2026 · **Branch:** `s10-t3-fixes`

## Status: ⛔ blocked, waiting for the pilots (S10-T2)

There are **no pilot problems yet**, because no pilot has run. Claude did **not** invent problems to fix: guessed
fixes would not be "what pilots found", and would waste the effort this task is meant to focus.

## What was prepared

- **Issue template** `.github/ISSUE_TEMPLATE/pilot_problem.md`: one GitHub issue per problem (in the private repo),
  with hurt × how-often scoring, roles only, and steps that use demo or anonymised data only.
- **Ranking rule** (also in [`pilots.md`](../../research/pilots.md)): score = hurt (1–3) × how often (1–3). Highest
  score first; on a tie, the one that stops a pilot producing a report wins.

## How the fixes will run (once problems exist)

1. Naman copies each problem from `pilots.md` into a GitHub issue with the template.
2. Claude ranks them and proposes the top 5 here; Naman agrees.
3. Each fix: its own branch `s10-t3-<n>-<name>` → tests → PR → CI green → merge (same rules as every stage).
4. Naman asks the pilot to try the fix and writes "confirmed" in the table.

## Top 5

| Rank | Problem | Score | Issue | Fix PR | Pilot confirmed? |
|---|---|---|---|---|---|
| 1 | _ | _ | _ | _ | ⏳ |
| 2 | _ | _ | _ | _ | ⏳ |
| 3 | _ | _ | _ | _ | ⏳ |
| 4 | _ | _ | _ | _ | ⏳ |
| 5 | _ | _ | _ | _ | ⏳ |

## Your part (waiting for Naman)

1. Finish at least 2 pilots (S10-T2) and fill in the problem table in `pilots.md`.
2. Tell Claude "pilot problems are ready"; Claude then builds the 5 fixes as separate PRs.
3. Ask each pilot to check their fix.
