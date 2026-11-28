# Stage 7 guide: product features

**Goal:** a **usable product for real companies**: accounts, separate organisations, a budget planner and a report.
**Time:** about 4–5 weeks at 20 hours a week (the biggest stage).
**Starts after:** Gate G6 (ML model).

## Why this stage matters

Until now, CRQ is a tool for one person on one computer. A real customer needs:
- to **log in**, so nobody else sees their data,
- **several companies** (a CA firm manages many clients) kept strictly apart,
- an answer to **"I have ₹2 lakh, what should I fix first?"** (the budget planner),
- a **report** to show their boss or auditor,
- history, exports, backups and an audit log.

> **Analogy:** a bank. Each customer logs in, sees only **their** account, can download statements,
> and every action is recorded. Stage 7 gives CRQ the same basics.

## How we work in this stage

Same as before. Security tasks (T1, T2) get **extra tests**, because a mistake there leaks customer data.
**One task = one branch → one PR → check → merge → next task.** Short report after every task.

## Golden rules for this stage

1. **Org A can never see org B's data.** Tested on every page, API call and WebSocket.
2. **Passwords are never stored**, only a strong one-way fingerprint (argon2).
3. **The planner shows its assumptions**, for example "these two fixes overlap".
4. **The report includes what was *not* assessed.** Honesty beats a pretty report.
5. **Backups are tested by actually restoring them** (on a copy).

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S7-T1 | Accounts (sign up, log in, security) | Claude builds · you check | ✅ built (⏳ your check) |
| S7-T2 | Organisations and roles | Claude builds · you check | ✅ built (⏳ your check) |
| S7-T3 | Budget planner | Claude builds · you check | ✅ built (⏳ your check) |
| S7-T4 | Print-ready report (PDF) | Claude builds · you check | ✅ built (⏳ your check) |
| S7-T5 | Compare assessments | Claude builds · you check | ✅ built (⏳ your check) |
| S7-T6 | CSV and JSON exports | Claude builds · you check | ✅ built (⏳ your check) |
| S7-T7 | Backup and restore | Claude builds · you check | ✅ built (⏳ your check) |
| S7-T8 | Audit log | Claude builds · you check | ✅ built (⏳ your check) |
| S7-T9 | Two-factor log-in with an authenticator app (added after S7-T8) | Claude builds · you switch it on | ✅ built (⏳ your check) |

## New words in this stage

| Word | Meaning |
|---|---|
| **Authentication** | Proving who you are (log in) |
| **argon2** | A modern, slow-on-purpose way to store password fingerprints, so stolen data is hard to crack |
| **Cookie (secure)** | A small token the browser keeps to stay logged in, protected from theft |
| **CSRF** | A trick where another website makes your browser act on CRQ; protection blocks it |
| **Rate limit** | Max login tries per minute, to stop password guessing |
| **Organisation (org)** | One customer company; all its data is kept apart |
| **Role** | owner (everything) / analyst (edit) / viewer (read only) |
| **Knapsack** | The maths of "best set of items within a budget" |
| **Brute force** | Trying every possible combination, used to check the planner on small cases |
| **Audit log** | A permanent record of who changed what, and when |

---

## S7-T1 · Accounts

**What and why.** Sign up and log in with argon2 passwords, secure cookies, CSRF protection and login rate limits. Pages, API and WebSocket all reject logged-out users.

**Your check**
```sh
.venv/bin/python -m pytest -v -k auth
```
Open the dashboard in a private window: you're sent to the login page.

**Understand it**
- Why store a password *fingerprint* instead of the password?

**Evidence:** `docs/evidence/S7/S7-T1-auth.md`

---

## S7-T2 · Organisations and roles

**What and why.** Every database query is filtered by the user's organisation. Roles limit what each person can do.

**Your check**
```sh
.venv/bin/python -m pytest -v -k isolation   # org A can never see org B
```

**Understand it**
- What would happen to CRQ as a business if one client saw another's data?

**Evidence:** `docs/evidence/S7/S7-T2-orgs.md`

---

## S7-T3 · Budget planner

**What and why.** The customer adds fix options (cost in ₹ + what each fixes) and a budget. CRQ re-simulates with each fix (using the same random numbers, so the comparison is fair) and picks the best set: **"spend ₹1.8 lakh → reduce expected loss by ₹9 lakh"**. On small cases, the optimiser is checked against brute force.

**Your check**
```sh
.venv/bin/python -m pytest -v -k planner   # matches brute force
```

**Understand it**
- Why use the *same* random numbers for "before" and "after" a fix?

**Evidence:** `docs/evidence/S7/S7-T3-planner.md`

---

## S7-T4 · Print-ready report

**What and why.** One page to print or save as PDF from the browser: summary, top risks, fix plan, **what was not assessed**, assumptions and data dates. No paid PDF service is needed.

**Your check:** press Cmd+P → Save as PDF; it looks right on A4.

**Understand it**
- Why put a "not assessed" section in a report meant to impress?

**Evidence:** `docs/evidence/S7/S7-T4-report.md` (with the sample PDF)

---

## S7-T5 · Compare assessments

**What and why.** "This month vs last month" and "before vs after the fix plan", showing the ₹ change per asset.

**Your check:** the comparison view shows the ₹ change for each asset.

**Understand it**
- Why do managers love "before vs after"?

**Evidence:** `docs/evidence/S7/S7-T5-compare.md`

---

## S7-T6 · Exports

**What and why.** Download findings and results as CSV (for Excel) and JSON (for other tools). Tests prove the files re-import cleanly. Cells starting with `=`, `+`, `-` or `@` are made harmless (prefixed with `'`), so a booby-trapped name can't run as a formula in Excel (**CSV injection**).

**Your check**
```sh
.venv/bin/python -m pytest -v -k export
```

**Understand it**
- Why does "your data is yours, export any time" build trust?

**Evidence:** `docs/evidence/S7/S7-T6-exports.md`

---

## S7-T7 · Backup and restore

**What and why.** A one-click or one-command backup (SQLite backup API) with rotated copies (e.g. keep the last 7). A **restore drill on a copy** proves it works.

**Your check:** run the restore drill and compare the data.

**Understand it**
- Why is a backup that was never restored "not a backup yet"?

**Evidence:** `docs/evidence/S7/S7-T7-backup.md`

---

## S7-T8 · Audit log

**What and why.** Every edit and import is recorded: who, what, when. The app can only **add** entries; it has no way to change or delete them (append-only).

**Your check:** edit an asset, then see the entry in the log.

**Understand it**
- Who would ask to see this log? (Hint: auditors.)

**Evidence:** `docs/evidence/S7/S7-T8-audit.md`

---

## S7-T9 · Two-factor log-in with an authenticator app (added after S7-T8)

**What and why.** A stolen password alone should not open CRQ. With two-factor log-in (2FA) on, CRQ asks
for the password **and** a 6-digit code from an app on your phone (Google Authenticator, Microsoft
Authenticator, Authy). The code changes every 30 seconds (TOTP). Optional, per person.

> **Analogy:** a bank card needs the card **and** the PIN. Here: the password **and** your phone.

**How it works (short).**
- Security card → "Turn on two-factor log-in" → scan the QR code (drawn by CRQ on your computer) →
  type the code → 2FA is on → **save the 10 recovery codes** (shown once; each works once).
- Log-in: password, then the code. Until the code is right you are "half logged in": nothing opens.
- Codes can't be reused; one 30-second step of clock difference is allowed; 5 wrong codes = wait 15 minutes.
- Turning it off needs the password + a code. An owner can reset 2FA for a member who lost their phone
  (not for themselves: use a recovery code). Everything is in the audit log.
- The secret is stored **encrypted** with `CRQ_SECRET_KEY` from `.env` (made automatically the first
  time). **Keep a copy of `.env` safe, apart from backups. Losing it means everyone's 2FA must be reset**
  (recovery codes still work).

**Your check:** switch it on for yourself, log out, log in with a code; try a used code (refused).

```
.venv/bin/python -m pytest -v -k totp
```

**Understand it**
- Why is a code from your phone stronger than a second password?
- Why must the recovery codes be kept away from the computer?

**Evidence:** `docs/evidence/S7/S7-T9-totp.md`

---

## Gate G7: Stage 7 is complete when ALL are true

- [ ] Two separate orgs work safely side by side (isolation tests pass)
- [ ] Logged-out users are rejected everywhere
- [ ] The planner matches brute force and shows its assumptions
- [ ] A report is produced end to end, including "not assessed"
- [ ] A restore drill succeeded
- [ ] The app still starts on 127.0.0.1:8002; everything merged through PRs

All eight tasks are built and merged (PRs #55–#62), plus S7-T9 (two-factor log-in), added after S7-T8. The gate is left for **your** checks above.

Say **"Stage 7 done, please verify"**.

## What you can say in interviews after Stage 7

- "I built multi-tenant isolation and proved with tests that one organisation can never read another's data."
- "I built a budget optimiser that picks the set of fixes reducing the most risk within the budget (0/1 knapsack), verified against brute force."
- "I designed reports that state what was not assessed, because honest limits build trust with auditors."
