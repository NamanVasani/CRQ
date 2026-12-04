# R1-C: owner-friendly cleanup (plain words)

**What the task is.** The usability audit of 2026-12-04 (items C1, C2, C5, C6, C7, C10–C13 and B7) found that
owners saw technical words and internal codes, that Habits and the Action Plan could disagree, that the CSV
template used programmer column names, that a permanent amber "Degraded" badge looked like a fault, and that
phones, viewers and slow saves were awkward. This task fixes those without touching the risk numbers.

Screenshots: "before" pictures are from the audit (`before/`), "after" pictures are made by the tests
(`tests/test_r1c.py`, run with `CRQ_EVIDENCE_SHOTS=docs/evidence/R1`).

## What changed, before → after

| Area | Before | After |
|---|---|---|
| Header badge (all pages) | Amber "Degraded: some data failed to refresh" all the time (NVD said "too many requests") | Owners see one calm sentence: "Threat data up to date" or "Threat data last updated 3 days ago" (grey, shown only from 3 days old). It looks at the daily lists (KEV, EPSS); the big NVD list is a saved copy and is allowed to be older. The Advanced view still shows "Degraded…" and the per-list detail. |
| "What changed" (dashboard and owner summary) | "You removed Backup drive (A-02d9894c)", "You marked a task done: control:mfa" | "You removed Backup drive.", "You marked a task done: Turn on 2-step login (MFA) for email and remote access." |
| Missing version message | "its CVE matches will show as "unknown"" | "add it later so CRQ can check it for known security holes" |
| Settings | "data/crq-backups … restore drill … docs/evidence/S7/S7-T7-backup.md"; "Show advanced details (CVE lists, charts, maths)" | "A safety copy of all CRQ data … test-opened right away … ask the person who set up CRQ"; "Show advanced details for your IT person: lists of known weaknesses, charts, how the numbers are worked out…" |
| For insurer / bank | Opened the same page titled "for the owner" | `/summary?for=insurer`, headed "Cyber risk summary for your insurer or bank" (a full insurer questionnaire is still a separate job: audit B6) |
| IT detail report | "Bad year (P95) ₹0" next to "Expected ₹18,000"; "Software weaknesses (CVE) ₹7.3 lakh" when 0 CVEs were found; "(docs/lambda_rule.md)"; "add fix options in the Budget planner" | "rare: ₹0 in 19 of 20 years", with one sentence explaining why; "Software risk (estimated; 0 known CVEs found, see section 4)" or "Software weaknesses (3 known CVEs found)"; no file paths; points to the Action Plan. Technical words (CVE, P95, λ) stay here, for the IT person. |
| Habits ⇄ Action Plan | "Mark done" on the MFA task, but Habits still showed the question unanswered | One answer: the Security Habits answer is the truth. "Mark done" sets it to Yes; "Undo" sets No; answering Yes in Habits moves the task to Done (dated); No puts it back on the list. |
| CSV template | `asset_name, criticality, internet_facing, loss_low_inr…`; errors "internet_facing must be yes or no, got 'maybe'" | Headers "System name, Type, How important (medium/high/critical), Reachable from internet (yes/no), Person in charge, Loss if hit – low ₹, … – likely ₹, … – high ₹, Software maker, Software name, Version". Old headers (and CRQ's own export) still import. Errors: "Row 4: 'Reachable from internet' must be yes or no, got 'maybe'", "Row 5: 'Loss if hit – likely ₹' (5) must be between 'Loss if hit – low ₹' and 'Loss if hit – high ₹'". |
| Phone (390 px) | My Business table cut off at "Version"; Edit/Delete off screen; header ~370 px tall | One card per system with small labels (Software, Version, Loss if hit, Status) and the buttons on screen; header keeps company name, status and Log out (Summary and Settings are in the menu) |
| Desktop menu | Dark menu stopped at 900 px on long pages | The dark band reaches the bottom of the page |
| Viewer role | Saw every Edit/Delete/Mark done/answer button and only learnt "your role can only look" after clicking | Those buttons are hidden; Habits shows only the chosen answer; a grey note says "You can look but not change things here (your role is viewer)" |
| Invite | "Invite code for a analyst: tjRs…" (a raw code) | "Invite link for an analyst: https://…/login?invite=… . Send it to them on WhatsApp or by e-mail …"; opening the link fills the code in |
| Slow saves | "Saved" appeared after ~3 s with nothing in between | After 300 ms a "Saving…" pill (with a still ring, since CRQ pages have no animations) appears and the clicked button is disabled until the save ends |

Before: `before/R1-C-before-A04_settings.png` (amber badge, backup paths), `before/R1-C-before-A_390_business.png`
(phone table cut off), `before/R1-C-before-A44_invite.png` ("a analyst"), `before/R1-C-before-B42_viewer_habits.png`
(viewer sees buttons), `before/R1-C-before-A13_csv_bad.png` (technical CSV errors), `before/R1-C-before-A23_actions_marked.png`.

After: `R1-C-owner-home.png`, `R1-C-owner-business.png`, `R1-C-owner-actions.png`, `R1-C-owner-habits.png`,
`R1-C-owner-alerts.png`, `R1-C-owner-settings.png`, `R1-C-insurer-summary.png`, `R1-C-it-report.png`,
`R1-C-phone-header.png`, `R1-C-phone-business.png`, `R1-C-viewer-habits.png`.

## How it is checked (tests)

`tests/test_r1c.py` (browser tests use Playwright, a robot that opens Chromium and clicks like a person):
- every owner page (Dashboard, My Business, Action Plan, Security Habits, Alerts & Reports, Settings) and the
  owner and insurer summaries contain none of: CVE, P95, P50, λ, lambda, EPSS, Monte Carlo, control:, docs/,
  KEV, NVD, Degraded, CVE matches, restore drill, data/crq-backups, ALE, or an internal ID like "(A-02d9894c)";
- the IT report has no file paths, no "bad year (P95) ₹0" and no "Software weaknesses (CVE)" label;
- Habits and the Action Plan stay in step (in Python and in the browser);
- the status badge is never "Degraded" for owners;
- at 390 px the page does not scroll sideways, the Delete button is on screen and the header is ≤ 140 px;
- a viewer sees no edit buttons and the "viewer" note; an invite link fills the code in;
- a save slower than 300 ms shows "Saving…".
`tests/test_csv_import.py`: plain headers, loose headers ("system name", "How important"), old headers, plain row
messages, low ≤ likely ≤ high.

## Tools used

- **pytest**: runs all the automatic checks. **Playwright + Chromium**: the browser robot for the screen tests and
  screenshots. **ruff**: checks the Python style. **GitHub Actions**: runs all of it again on GitHub before merging.

## Not done here (open)

- The CSV "How important" column accepts medium / high / critical only (CRQ has no "low" level today); adding
  "low" changes the risk model, so it was left for a decision.
- A real insurer questionnaire (audit B6) and per-task IT how-tos (C8) are bigger jobs.
- Viewer buttons are hidden by the screen only; the server already refuses viewer changes (403), as before.
