# V2-P2: Action Plan and Security Habits

## In plain words

**What the task is:** give owners a clear to-do list ("what do I fix first, what does it cost, what does it save?")
and turn the technical "controls" into simple yes/no questions about their day-to-day habits, with a score.

**What I did:**

- **Action Plan** (`#actions`): a ranked to-do list built automatically from what CRQ already knows:
  - one "Update <program> on <thing>" task for every program with known weaknesses (from the findings);
  - one task for every protection not in place yet (2-step login, automatic updates, offline backup, training, EDR).
  Each row shows **cost**, **time** and **₹ saved a year**, best saving first. The saving is the existing budget
  planner's number for that task alone (same random years before and after, so it is fair).
  An optional **budget box** ("Show what fits") runs the planner's knapsack and tags the tasks "In your budget",
  with the total cost and the saving together. **Details** reveals the weakness IDs (CVE numbers, for the IT
  person) and why the task matters. **Mark done** moves a task to *Done* (with **Undo**). A protection task marked
  done also answers that habit "yes", so the ₹ figures change at once; an update task tells the owner to enter the
  new version so CRQ can check it (unknown is never treated as safe).
- **Security Habits** (`#habits`): 14 plain yes/no questions, **score out of 100** (yes answers ÷ 14), and for the
  5 habits the ₹ model covers (2-step login, offline backup, updates, EDR, training) the ₹ a year it saves (or
  would save). The other 9 (own logins, leavers, admin rights, Wi-Fi, incident plan, customer data, privacy
  notice, 180-day logs, CERT-In 6-hour reporting) say honestly "counts for your score and compliance (not counted
  in ₹ yet)"; they feed the compliance bars in P3. Answers save as you click; the expert "My protections" card
  shows the same answers (one source of truth).
- New API: `GET /api/v2/actions?budget=`, `PUT /api/v2/actions/done`, `GET /api/v2/habits`, `PUT /api/v2/habits`
  (per organisation; changes need analyst/owner; audit-logged as `action.done` / `action.undone` / `habits.change`).
  **No database change**: done marks in `risk_settings` (`actions:done`), the 9 extra habits in `habits:answers`,
  protections in the existing `controls:answers`. Typical costs and times: [docs/v2_customer_rules.md](../../v2_customer_rules.md).

**Tools used (explained simply):**

- **Budget planner + knapsack** (existing CRQ engine): a "knapsack" is the maths for "which items give the most
  value without going over a budget"; CRQ already had it, verified against trying every combination.
- **Monte Carlo simulation** (existing): plays 10,000 possible years to get the average ₹ loss with and without a
  habit; the difference is the ₹ saved.
- **FastAPI**, **SQLAlchemy**, **plain JavaScript** (`app/web/static/js/actionplan.js`), **pytest**, **Playwright**,
  **ruff**: as in P1 (web addresses, database access, page code, tests, a hidden browser, code-style check).

## Tests

- `tests/test_customer_v2.py` (+6): tasks have cost/time/saving and are ranked; a budget picks what fits (₹0 →
  only free tasks); Mark done / Undo, a protection task changes the risk and answers the habit, wrong keys and
  viewers refused, per organisation; Details keeps the CVE IDs; 14 questions with ₹ only for the 5 modelled ones;
  saving answers changes score, the expert controls and the risk; only sent answers change.
- `tests/test_browser.py` (+2, module list +2): the Action Plan clicked end to end (Details shows CVE IDs only on
  click, budget tags, Mark done → Done list and the habit is "yes", Undo); Security Habits score 0 → 7 → 14 / 100,
  ₹ texts, and the expert "My protections" card shows the same answer.

## Screenshots

| What | Screenshot |
|---|---|
| Action Plan with a ₹20,000 budget | ![Action Plan](V2-P2-action-plan.png) |
| Security Habits | ![Security Habits](V2-P2-security-habits.png) |
