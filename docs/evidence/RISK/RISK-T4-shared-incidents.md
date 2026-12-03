# RISK-T4: shared incidents (one incident, several systems)

**Date:** 4 December 2026 · **Branch:** `risk-t4-shared-incidents` · **Maths changed:** yes (`crq-engine-v4`, `shared-v1`,
`planner-v4`) · **Stored customer data changed:** no · **Migration:** none · **Live database:** only read (copied with the
SQLite backup API into the scratch folder)

## What the task was (plain words)

CRQ added up every system's yearly loss as if each system rolled its own dice. Real incidents don't work like that:
ransomware spreads through the internal network, one bad product version is attacked wherever it runs, a stolen VPN
password opens the inside. When systems fall together, the company's **bad years** are worse than the "independent"
sum shows. The fix had to stay simple and explainable, keep each system's own numbers, avoid counting a loss twice, and
keep every cap.

## What was done

**The rule (`app/risk/shared.py`).**

1. **Groups are found automatically** from data CRQ already has:
   - **Same product**: every asset running the same vendor + product (only if 2 or more do). Strength **50%**.
   - **Inside the network**: internal (not internet-facing) assets, remote-access assets (type or name says VPN,
     remote access, remote desktop, RDP), and the **Ransomware** and **Stolen password** scenarios. Strength **30%**.
2. **Each simulated year**, a group is a "shared year" with chance = its strength. In a shared year **one dice roll**
   is used for every member instead of each member's own roll. A member is hit when the roll is below its own yearly
   chance, so a bad roll knocks over every weak member in the same year.
3. **Combination rule (no double counting).** The shared roll *replaces* the member's own roll; it is never an extra
   hit. A system is still hit at most once a year (λ rule v2), each hit still costs its own PERT amount cut at the
   per-incident turnover cap (50%), and the company year is still cut at the company-wide cap (100%, RISK-T3). A system
   in two groups uses the first group with a shared year (products first, then network).
4. **Each system's own numbers do not change.** Its roll is always a fair 0-1 roll (its own or the group's), so its
   yearly chance 1 − e^(−λ) and cost are exactly as before. Per-asset and per-scenario expected loss, P95 and curves
   are unchanged (on the copy: identical to the rupee). Only company totals change: P50, P95, the loss curve and,
   when the company cap bites, the capped average.
5. **Tuning (cheap override).** `GET /api/risk/shared` shows the groups, members, strengths and plain sentences;
   `PUT /api/risk/shared {"network": 0.5}` (analyst or owner) changes a strength; `null` goes back to the default;
   `0` turns that kind of group off. Stored as risk setting `shared:strength`, audited (`shared.change`).

**Where it is used.** Dashboard company figures (`app/services/assessment.py`, new `shared` block in the payload),
saved checks (`app/risk/snapshot.py`: groups are stored in the run's inputs so a re-check repeats them exactly), and the
budget planner (`app/risk/planner.py`, same shared years before and after a fix). The "explain this number" panel for
the company P50/P95 lists each group in one sentence, and the common assumption now says how shared incidents work.

**Versions.** `crq-engine-v4 (lambda-v2, scenarios-v2, controls-v1, shared-v1)` and `planner-v4`. Checks saved before
this have no groups in their inputs, so Re-check runs them independently and they still match; they show "made by an
older model" as before.

## Before and after: org 1 on a copy of `evergreen.db` (10,000 simulated years, seed 1, ₹ crore)

| Company total | Before (independent) | After (shared incidents) |
|---|---|---|
| **No turnover band** (today's live data): expected loss | 53.16 | 53.16 (sum of averages, unchanged by design) |
| P50 · P95 | 51.54 · 75.68 | 51.46 · **76.47** |
| **Band ₹5-50 crore** (cap ₹20 crore): expected loss | 20.00 (cap bites in 99.92% of years) | 20.00 (99.93%) |
| P50 · P95 | 20.0 · 20.0 (the cap) | 20.0 · 20.0 |
| **Band + Small/Medium/Large sizes** (after `reset_demo_losses.py`, on a second copy): expected loss | 8.196 | 8.187 |
| P50 · P95 | 8.09 · 11.07 | 8.07 · **11.14** |

Software-weakness loss curve (amount exceeded in 90% … 10% of years, ₹ crore), sized case:

| Chance a year | 90% | 70% | 50% | 30% | 10% | worst year |
|---|---|---|---|---|---|---|
| Before | 6.15 | 7.24 | 8.04 | 8.93 | 10.28 | 15.51 |
| After | 6.10 | 7.21 | 8.02 | 8.93 | 10.33 | 15.54 |

No band, same curve: 10% point 70.14 → 70.58, P95 75.63 → 76.37; band ₹5-50 crore before the company cap: 10% point
49.42 → 49.79, P95 51.67 → 51.94.

**Per system: unchanged.** Every asset's expected loss and P95 are identical before and after in all three cases
(sized case, ₹ crore, expected · P95): Logistics Customer Portal 2.093 · 3.283, Partner File Exchange 2.086 · 3.287,
Remote Access Gateway 2.057 · 3.253, Corporate Email 0.743 · 1.284, Engineering Knowledge Base 0.645 · 1.269, Shipment
Production Database 0.481 · 2.553, Billing Payment Gateway 0.029 · 0, the other four below ₹0.01 crore.

**How strong is the effect?** Sized case, network strength 0 / 30% / 60% / 100%: P95 ₹11.07 / 11.14 / 11.23 / 11.29
crore; expected loss stays ₹8.19 crore. Strength 0 gives exactly the old numbers.

**Why so small here.** The groups on this company: *Inside the network* = Shipment Production Database, Employee Laptop
Fleet, Legacy Finance File Server, Customer Document Archive, Remote Access Gateway, Engineering Knowledge Base,
Ransomware, Stolen password. No product runs on two assets, so no product group. Most of the money comes from systems
hit in ~99% of years anyway (Remote Access Gateway, Partner File Exchange, Portal): they are already "hit together"
nearly every year, so lining up the dice changes little. The effect is bigger for companies with many systems that are
each hit rarely (see the test case below), which is exactly where independent sums are most misleading.

## Tests (`tests/test_risk_t4.py`, 19 tests, 3 with Hypothesis)

| Test | What it proves |
|---|---|
| marginals (Hypothesis) | each member's hit rate stays its own chance (within random wobble), cost unchanged, at most one hit a year, average loss unchanged |
| exactly independent | no groups or strength 0 gives the old years bit for bit; saved runs without groups re-run unchanged; asset figures identical |
| worst years (Hypothesis) | with shared incidents the company's spread and the average of the worst 5% of years never go down (same average) |
| **P95 can drop: documented** | two systems each hit in 3% of years: independent P95 = one loss (some loss in 5.9% of years); fully shared P95 = ₹0 (losses in only 3% of years, but then double). That is why the property test checks the worst-5% average, not P95: P95 is one point and can move either way |
| more strength, more joint years | years where all members are hit together never fall as strength grows |
| caps (Hypothesis) | per-incident and company caps still hold |
| seed | same seed same years; different seed different years; inputs never changed in place; a saved check re-runs bit for bit |
| groups, validation, API, explain, planner | groups from product / internal / VPN / scenarios; strength 0..1 checked; GET/PUT; explain mentions the groups; planner uses one set of shared years |

Changed tests: `tests/test_snapshots.py` (model version string), `tests/test_structure.py` (new path `/api/risk/shared`).

## Open questions for Naman

1. **Strengths 50% / 30% are guesses** (labelled heuristic). Keep, or pick other values?
2. **A shared incident is not capped as one incident.** If ransomware hits 5 systems in one year, each is cut at 50% of
   turnover, and the year at 100%, but the 5 together are not cut at 50%. Cap the group's year at the per-incident cap?
   (It would lower marginals slightly, so it was left out.)
3. **Per-asset override of membership** (e.g. "this internal server is isolated") is not built; only per-kind strength.
4. The scenario panel's own "total" P95 still treats the five scenarios as independent; only the company total links
   Ransomware and Stolen password with the network.

## Tools used (explained simply)

- **Python + NumPy**: plays 10,000 imaginary years; the new part swaps some systems' dice for a shared dice in "shared years".
- **sqlite3 backup API**: copied the live database read-only into the scratch folder; all numbers come from the copy.
- **pytest + Hypothesis**: Hypothesis invents hundreds of random companies (chances, costs, strengths, caps) to try to
  break the rules "own chance unchanged", "worst years never milder", "caps never exceeded".
- **ruff** (style check) and **GitHub Actions** (runs every check again on GitHub).
