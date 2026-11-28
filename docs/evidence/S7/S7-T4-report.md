# S7-T4 evidence: print-ready report

**Date:** 28 November 2026 · **Branch:** `s7-t4-report`

## What was built

- **`/report`** (any role, own organisation only; top-bar "Report" button, and "Report with this plan"
  in the Budget planner) and **`/api/report`** (the same as JSON). `?budget=2,00,000` adds the plan.
- Six sections (`app/services/report.py`):
  1. **Summary**: expected loss per year (all risks), CVE part with its ± and bad year, other risks.
  2. **Top risks**: top 5 assets (KEV marked), the five non-CVE risks (default or your values),
     top counted findings with their λ sentence.
  3. **Fix plan**: the budget planner's best set, headline, chosen fixes, its assumptions.
  4. **Not assessed**: "unknown" findings with the reason, software CRQ can't check, assets with
     no loss estimate / no software, software without a version, self-reported assets, stale threat
     data, protections answered "no", and a fixed list of what CRQ doesn't model at all (insider
     threats, physical events, provider outages, zero-days, fines beyond the secondary share).
  5. **Assumptions**: λ rule and its heuristic note, loss estimates and secondary share, scenario and
     control defaults with their source, independence, unknown ≠ safe, ML score display-only.
  6. **Data dates**: each feed's last success, last refresh, latest frozen snapshot + fingerprint.
- Every ₹ is the same figure the dashboard shows (and can explain). Every value is HTML-escaped.
- **A4 print styles** (`static/css/report.css`: `@page { size: A4 }`, no breaks inside a section, the
  Print button hidden on paper). **No paid PDF service**: Cmd+P → Save as PDF in any browser.
  No CDN, no internet.

## Sample PDF

`docs/evidence/S7/S7-T4-report-sample.pdf`: made by headless Chromium (Playwright) from `/report?budget=2,00,000`
on a **temporary database with the fictional demo company** and fixed test threat data (EPSS 0.20,
CVSS 7.5), app on a free port, no internet. Page 1 checked visually: A4, summary boxes, top-risks
tables; sections 3–6 follow on the next pages.

## Tests (`tests/test_report.py`, 5 tests, + 1 browser test)

- numbers add up (total = CVE + other) and equal the dashboard's;
- "Not assessed" lists the unknown Log4j finding (version "I don't know") with its reason;
- fix plan: "no plan yet" → "no budget given" → "Spend ₹40,000 → reduce expected loss by ₹…";
- an asset named `<script>…` is escaped; the page uses only CRQ's own files; A4 print CSS present;
- logged out → login page; org B's report shows none of org A's assets;
- browser: opens from the top bar, all six headings, printed to PDF: every page is A4 (595.9 × 842.9 pt).

## Your check (Naman) ⏳ waiting for you

Open the dashboard → **Report** → press **Cmd+P → Save as PDF**; it looks right on A4.

**Understand it:** why put a "not assessed" section in a report meant to impress?
(An auditor or a boss trusts a report more when it says what it could NOT check. Without it, a low
number might mean "safe" or might mean "we didn't look", and a missing version could hide a real
weakness. Honest limits protect the customer and CRQ's reputation.)

## Flaky test seen and fixed (and a small security improvement)

In the PR check, `test_browser_isolation_owner_sees_people_and_makes_an_invite` errored **once**
while logging in (the Mac was busy: the suite took 114 s instead of ~80 s). It passed 8 of 8 runs
locally. Likely cause: the test clicked "Log in" before `login.js` had loaded, so the browser
submitted the form by itself. That also showed a real risk: a plain form submit would have put the
password in the address (URL). Fixed: the login form now uses `method="post"`, and its buttons stay
disabled until `login.js` has loaded (Playwright waits for them). New test checks both.
