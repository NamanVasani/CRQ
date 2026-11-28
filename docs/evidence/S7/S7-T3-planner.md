# S7-T3 evidence: budget planner

**Date:** 28 November 2026 · **Branch:** `s7-t3-planner`

## What was built

- **Fix options** per organisation (`PUT /api/planner/options`, analyst or owner): a name, a one-time
  cost in ₹ (your estimate), and what it fixes: CVEs on assets and/or controls from the controls
  questionnaire. Options are checked (a CVE must really count on that asset; known controls only).
- **Plan** (`GET /api/planner/plan?budget=2,00,000`, any role): `app/risk/planner.py`.
  1. **Same random numbers before and after** (common random numbers): every asset and scenario
     draws its random years once, from a seed that never depends on λ. Attacks per year = Poisson(λ)
     read from the same uniform number (inverse CDF); cost = severity scale × the same PERT draw.
     So an untouched asset gives *exactly* the same years before and after a fix.
  2. Each option's saving on its own (expected loss per year), payback in years.
  3. **0/1 knapsack** (dynamic programming over exact rupee costs) picks the set with the biggest
     total saving within the budget; ties go to the cheaper set.
  4. The chosen set is **simulated together**, so the headline is the real combined saving.
  5. **Assumptions** listed with every plan, including overlaps ("these two fixes overlap"), options
     that save nothing, options too expensive for the budget, and λ overrides that block a fix.
- **UI card** "Budget planner: what should I fix first?": add options with tick boxes for CVEs and
  controls, enter a budget, see the headline, chosen fixes, before → after per asset, assumptions.

## Real run (demo data, temporary database, fixed threat data)

```
Spend ₹1,80,000 → reduce expected loss by ₹10,60,866 a year
before {'ale': 2030034.84, 'p95': 4895909.28} after {'ale': 969169.12, 'p95': 2967918.83} sum of separate 1389568.6
  Patch Log4j on the portal    cost   40000  saves alone    369,214  CHOSEN
  Patch the VPN                cost   60000  saves alone    305,596  CHOSEN
  Patch MOVEit                 cost  150000  saves alone    519,287
  MFA for everyone             cost   25000  saves alone    132,609
  Patching policy (30 days)    cost   80000  saves alone    714,759  CHOSEN
   Logistics Customer Portal 388572.74 -> 9045.41
   Remote Access Gateway 319405.12 -> 7055.6
   Partner File Exchange 542689.88 -> 271736.34
 - Before and after use the same random numbers (common random numbers), so the difference comes from the fixes, not from luck.
 - ... The chosen set is then simulated together: ₹10,60,866 together vs ₹13,89,569 if the separate savings simply added up.
 - "Patch Log4j on the portal" fixes CVEs while another option adds a control that lowers all CVE risk; each one's saving is smaller when both are done.
knapsack ([0, 1, 4], 180000, 1389568.6) brute force ([0, 1, 4], 180000, 1389568.6)
```

The overlap note matters here: patching Log4j and a patching policy both lower the same risk, so
together they save ₹10.6 lakh, not ₹13.9 lakh. CRQ shows the real ₹10.6 lakh.

## Tests (`tests/test_planner.py`, 13 tests, + 1 browser test)

- **knapsack = brute force** on 100 random small cases (Hypothesis: up to 8 options, negative
  savings, zero costs, zero budget): same saving, same cost, within budget;
- on **real simulations**, for 5 budgets, the planner's set equals brute force over every set
  simulated together (options on different assets: the sum is exact);
- Poisson counts: mean = λ, never more attacks when λ drops; untouched assets identical before/after;
- overlaps are listed, and the combined saving is below the plain sum;
- every ₹ explained: per-asset + per-scenario changes add up to the headline saving;
- option checks; API per org, reproducible (same call twice = same answer), viewers can plan but not edit;
- browser: two options, budget ₹50,000 → one chosen, headline and assumptions shown.

## Honest limit

The knapsack adds single-option savings. When options overlap, a different set could save a little
more when simulated together. CRQ says so in the assumptions and always reports the real combined
figure, never the sum. (Checking every set on real simulations takes 2ⁿ runs: fine in tests, too
slow for many options in the app.)

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m pytest -v -k planner   # matches brute force
```

**Understand it:** why use the *same* random numbers for "before" and "after" a fix?
(With new random numbers, "after" could look better or worse just by luck, and a small real saving
would be lost in that noise. With the same random years, the only thing that changed is the fix, so
the difference is the fix's real effect. It's like testing two medicines on the same patients.)

## Flaky test seen and fixed

`test_browser_auth_login_shows_user_and_logout_locks_the_dashboard` (from S7-T1) failed **once in
the PR check and once in 6 local runs**: after "Log out", several of the page's requests got 401
at the same moment and each started its own trip to the login page; two navigations at once abort
each other. `auth.js` now goes to the login page only once. After the fix: **12 of 12** runs passed.
