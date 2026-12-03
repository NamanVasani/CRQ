# UI-W2: the approved wireframe, part 2 (Action Plan, Security Habits, Alerts & Reports, Settings)

**Date:** 4 December 2026 · **Branch:** `ui-w2-plan-habits-reports-settings` · **Migration:** none

## What the task was (plain words)

Finish the approved wireframe: the last four customer screens, with the same look as UI-W1.

## What was done

| Screen | Change |
|---|---|
| Action Plan | "Done x / N" and "Risk now" boxes; budget box ("Pick the best fixes", optional, ₹ and commas accepted); each task is a numbered card with why, **Cost / Time / Saves per year**, **Mark done**, and a **"Details for your IT person"** button that reveals the weakness IDs (aria-expanded) |
| Security Habits | **Yes / No / Not sure** buttons per question (aria-pressed, 44 px); live **score / 100** with a bar. "Not sure" counts as no (CRQ cannot assume a protection it is not sure of) and is remembered (`habits:unsure`) so the screen shows it after a reload |
| Alerts & Reports | alert cards with **Urgent** (last 7 days) / **Soon** (older) and **Fix now** → Action Plan; three report cards (Owner summary, IT detail report, For insurer / bank); **Compliance readiness** bars with **"Beta · indicator, not a certificate"**; **progress bar chart** of the last 6 saved checks (the table stays) |
| Settings | **Business profile** (name for owners, turnover band; the risk numbers update at once); **My account**: Change password in a dialog, 2-step login status (On / Off, Manage); team + invite; alert channels; **Your data**: "Download all my data" (new `GET /api/export/all.json` = the three exports in one file), **Delete my account**; **Expert view** switch that shows the old advanced modules |

### Honest choices

- **Reports are print pages, not PDF files.** The buttons say "Open & save as PDF": CRQ opens a print-ready page and
  the browser's Print → Save as PDF makes the file. "For insurer / bank" opens the same 1-page owner summary (risk in ₹,
  habits, readiness); there is no separate insurer report yet. **Naman may want a dedicated one later.**
- **Delete my account is not automated.** The button opens a dialog that says so plainly, deletes nothing, and offers
  "Download all my data". **Naman must decide** whether self-service deletion should be built (and how backups are handled).
- "Urgent" = an alert from the last 7 days; a date that cannot be read is shown as Urgent, never hidden as "Soon".

## Tests

| Test | What it proves |
|---|---|
| `tests/test_ui_w2.py` (new: 3 API + 5 Playwright) | Not sure is stored as no, remembered, and cleared by yes/no; a wrong answer is refused; urgency rule; all.json has the three parts. Browser: Action Plan stats, figures, Details, budget, Mark done; Habits buttons, live score, Not sure after reload, 44 px; Alerts urgent card + Fix now, 3 report cards, Beta badge, bars, chart grows with saved checks; Settings card order, rename + band (Dashboard shows % of turnover), password dialog (Escape closes), honest delete dialog, Expert view; phone width |
| `tests/test_browser.py` | updated for task cards, answer buttons and the password dialog |

Full suite: 772 passed, 0 skipped; ruff clean.

## Screenshots

![Action Plan](UI-W2-action-plan.png)
![Security Habits](UI-W2-security-habits.png)
![Alerts & Reports](UI-W2-alerts-reports.png)
![Settings](UI-W2-settings.png)
![Password dialog](UI-W2-settings-password-dialog.png)
![Phone: Action Plan](UI-W2-phone-actions.png)
![Phone: Settings](UI-W2-phone-settings.png)

## Tools used (explained simply)

- **HTML `<dialog>`**: a built-in pop-up window of the browser (Escape closes it, focus returns), no library needed.
- **Playwright**: a real headless Chrome clicks every screen like a person and takes the screenshots.
- **pytest / ruff / GitHub Actions**: run the tests, check the style, and run everything again on GitHub.
