# FIX-M3: Alerts & Reports, Settings, sign-up / log-in and the menu

How it was checked: CRQ was started twice on spare ports, never on 8002 and never on the real database:
(a) a brand-new empty database, signing up as a new shop "Sharma Traders";
(b) the made-up demo company (`CRQ_SEED_DEMO=on`).
A hidden browser then used every button on these screens like an owner would, on a laptop screen and on a
390-pixel-wide phone screen. The screenshots are in `FIX-M3/` ("before-…" and "after-…").

## Problems found (before)

| # | Where | What was wrong |
|---|---|---|
| 1 | Alerts | "No alerts. Good news…" did not say what CRQ was actually watching. On the demo company, 4 of 12 programs can't be checked at all, and on an empty account nothing is watched. (before-demo-10-alerts) |
| 2 | Alerts | "Get these on Telegram or e-mail" was always shown, even though this CRQ can't send either. |
| 3 | Menu | No sign of new alerts in the menu. |
| 4 | Alerts | "Fix now" opened the Action Plan at the top, not at the task for that program. |
| 5 | Reports | "For insurer / bank" was the owner summary again with a different heading. No yes/no security table, no business details, no incidents, no software status. (before-demo-20-…) |
| 6 | Reports | Long help box and the technical note "CRQ does not make the PDF file itself". |
| 7 | Settings | "Delete my account" deleted nothing ("not automated yet, ask the administrator"). (before-demo-31-delete) |
| 8 | Settings | "Send alerts to my e-mail" answered "Alerts will be e-mailed to you" while e-mail could not be sent; the status said "the owner adds its key to .env". |
| 9 | Settings | 2-step login appeared twice (a badge with "Manage" in My account, and a separate card). |
| 10 | Settings | Clutter for an owner: role explanations about "organisations", backups, "New organisation", six CSV/JSON links, and a second summary button. |
| 11 | Settings | Turnover shown as 20000000 (no commas). The "records you keep" question (asked by insurers) could not be answered anywhere. |
| 12 | Settings (phone) | The team table was cut off on the right: the role box was half hidden. (before-demo-40-phone-settings) |
| 13 | Settings | The Expert view switch gave no answer when clicked; Save, invite and downloads gave little or no "it worked" message. |
| 14 | Header | "Cyber risk quantification", a role chip "owner", and Summary / Settings buttons repeating the menu. |
| 15 | Log-in | The invite-code box and "argon2" text were always shown; "Create account" stayed visible when sign-up was closed (a dead button); no "Logging in…" while waiting. |
| 16 | Dashboard checklist | "Set up alerts (e-mail or Telegram)" could never be done when this CRQ can't send. |
| 17 | Owner summary | Pointed to "Reports & Compliance", a page that no longer exists. |
| 18 | Compliance | Badge said "Beta". |

## Fixed (after)

1. **Alerts** say what is watched: "CRQ checks every day for new attacks on 8 of your 12 programs (…). 4 can't be checked
   automatically (…): keep them updated yourself." With no software: "Add your software in My Business so CRQ can watch it."
   (after-empty-10-alerts)
2. The e-mail / Telegram line and the Settings card appear **only when this CRQ can really send**. Each channel shows only if it works.
3. The menu shows a **red number** next to "Alerts & Reports" for new alerts (last 7 days).
4. **Fix now** opens the Action Plan and scrolls to, and outlines, the update task for that program.
5. **"For insurer / bank" is a real separate report** (after-empty-20-insurer-report):
   business profile (kind of business, people, turnover, records kept); a yes/no table of 11 controls insurers ask
   about (offline backups, 2-step login, updates, antivirus/EDR, training, incident plan, remote access and vendors,
   payment checks, own logins, leavers, logs); software status (checked / out of support / known problems / not checkable);
   past incidents as declared; date, "Prepared by" and a signature line. Every missing answer says **"Not answered"**
   with an "Answer now" link (Security Habits, Settings, or the new "Three questions insurers ask" card).
6. Report cards have one plain line each; the help box and the PDF note are gone.
7. **Delete my account works.** The owner types the business name (the button stays grey until it matches). CRQ then deletes
   the business's systems, answers, saved checks, alerts and invites, and the log-ins of people who are in no other
   business; it writes one entry in the audit log, logs out and shows "Your account and your business data were deleted".
   Tested only on temporary databases. (after-empty-50-delete, after-empty-51-deleted)
8. No more false "will be e-mailed" and no ".env" words.
9. 2-step login is one card, "2-step login", with its on/off status.
10. Owners see: Business profile, My account, Your team (invite link), Your data (2 downloads + Delete), Expert view,
    2-step login. Backups and "New organisation" moved to the Expert view.
11. Turnover shows as 2,00,00,000. New "Customer / patient records you keep" box; saving says "Saved ✓".
12. The team table fits a phone screen (no part cut off). (after-empty-40-phone-settings)
13. Every button answers: "Saved ✓", "Password changed ✓", "Making the link…" then the link (also copied), "Download started ✓",
    Expert view "On / Off", "Saving…" on Save today's check.
14. Header: business name, threat-data status, e-mail and **Log out**. The current page in the menu has a green bar.
15. Log-in page: invite box only when opening an invite link; "Create account" hidden when sign-up is closed;
    "Logging in…" / "Creating your account…" while waiting. (after-empty-01-login)
16. The checklist step about e-mail/Telegram is hidden when this CRQ can't send, and is not counted.
17. The owner summary now points to "Alerts & Reports".
18. Badge now reads "Readiness only, not a certificate".

## Checked

- New tests `tests/test_fix_m3.py`: the insurer report's content and "Not answered" links, its answers, honest alerts,
  account deletion on temporary databases (data gone, the person in another business kept, audit entry kept, frozen-check
  guard put back, a second business deleted without touching the first), and browser runs on laptop and phone.
- Full test suite, lint (ruff) and GitHub checks.

## Not fixed here

- E-mail / Telegram sending still needs the person running CRQ to add the keys; without them, alerts show in the app only
  (now said honestly). A hosted sender that works with no set-up is a separate job.
- Deletion is immediate (no 7-day "undo" period). Old safety copies (backups) made before the deletion are replaced over time
  (the newest 7 are kept), not erased at once.
