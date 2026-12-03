# UI-W1: the approved wireframe, part 1 (look, menu, Dashboard, My Business)

**Date:** 4 December 2026 · **Branch:** `ui-w1-shell-dashboard-business` · **APIs:** existing ones reused; two small
additions to existing answers (no new endpoint, no migration)

## What the task was (plain words)

Naman approved a wireframe for the customer screens. This first part makes CRQ look like it and rebuilds the
first two screens; part 2 (UI-W2) does Action Plan, Security Habits, Alerts & Reports and Settings.

## What was done

| Part | Change |
|---|---|
| Look | dark navy menu `#0F1B2D` with the active item `#1E3450`, "CRQ." logo with a teal dot `#3CC7AE`, page `#F4F6F9`, white rounded cards, teal buttons `#0E7C6B` (hover `#0A5C50`), amber `#FEF3E2/#8A4B00` warnings, red `#B42318`, blue `#2F5DA8` bars, text `#0F1B2D/#4A5A6E`. Font: Inter when the computer has it, else the system font (no font download: the strict CSP allows no outside origin, and it costs ₹0). Light theme only, as in the wireframe. |
| Menu | six modules in the approved order: Dashboard, My Business, Action Plan, Security Habits, **Alerts & Reports** (the two old modules are one now; the old `#reports` address still opens it), Settings. The Advanced view's expert modules are unchanged below them. On a phone the menu sits on top and wraps. |
| Dashboard | greeting with the business name and when the threat data was last checked; "+ Add software" → My Business; one summary card: **risk level pill**, **likely loss as a range** (P25–P75 of the simulated years, from RISK-T3) with **"A bad year (1 in 20)"** (P95), **habits score with a bar**; under it the expected loss, the rule and the turnover note/nudge; three highlight cards (biggest risk, quickest win, what changed) with links; **"Where the risk is"** bars per system (+ the other risks) |
| My Business | three tabs (Answer simple questions / Add manually / Upload a list; arrow keys move between tabs). **Add manually**: system name, type, software, version (optional), loss Small / Medium / Large (sized from the turnover band, same presets as the wizard) or your own ₹, reachable from the internet; **Save** and **Save & add another**. **Upload a list**: template link, drop zone (drag a file or choose one), Upload. Below: **everything you added** with System, Software, Version, Loss if hit, **Status** (N weaknesses / Add version / Add software / Up to date), **Edit** and **Delete** per row, and **Download as CSV** |
| Edit | uses the existing `PUT /api/inventory/assets/{id}`: the form fills in, "Save changes" updates it; a system with several programs keeps the others (the form says so) |
| API additions | `/api/inventory` rows gain `weaknesses` and `needs_version` (for the status); `/api/v2/summary` gains `systems`, `other_risks_total`, `habits_score`, `last_checked` |

Choices: the size → criticality mapping for hand-added systems is Large → critical, Medium → high, Small → medium
(the same as `scripts/reset_demo_losses.py`); "likely loss" = P25–P75 (half of the simulated years land inside).

## Accessibility and safety

Real buttons, links and labels; tabs use `role="tab"` with `aria-selected`; touch targets at least 44 px (tested);
text contrast at least 4.5:1 (tested on the menu, labels, hints, pill, bars and buttons); no inline script or
style (bar widths are set through the style object, which the strict CSP allows); server text always via
`textContent`. No CSP error in the browser console (tested).

## Tests

| Test | What it proves |
|---|---|
| `tests/test_ui_w1.py` (new, 4 Playwright tests) | the six modules in order; the wireframe colours on the menu, page, logo dot and buttons; contrast ≥ 4.5:1; `#reports` opens Alerts & Reports; Dashboard pill, range, bad year, habits score, three cards, bars, nudge, "+ Add software"; My Business tabs (also by keyboard), add manually (with a refused empty name), Save & add another, status badges, Edit (version and size), own ₹ amount, Delete, drop zone; phone width without sideways scrolling and 44 px targets; no CSP errors |
| `tests/test_browser.py` | updated: six customer modules, Reports inside Alerts & Reports, "Delete" instead of "Remove", the Upload tab |

Full suite: 763 passed, 0 skipped; ruff clean.

## Screenshots

![Dashboard](UI-W1-dashboard.png)
![Add manually](UI-W1-business-manual.png)
![Everything you added](UI-W1-business-list.png)
![Upload a list](UI-W1-business-upload.png)
![Phone: Dashboard](UI-W1-phone-dashboard.png)
![Phone: My Business](UI-W1-phone-business.png)

## Tools used (explained simply)

- **HTML + CSS + plain JavaScript**: the page itself; no framework, nothing downloaded from the internet.
- **Playwright**: drives a real (headless) Chrome like a person: clicks tabs, fills the form, edits, deletes,
  measures sizes and colours, and takes the screenshots above.
- **pytest / ruff / GitHub Actions**: run every test, check the code style, and run it all again on GitHub.

## Follow-up fix (PR "UI-W1 fix")

GitHub's test run (Linux fonts, slightly wider than macOS) found the expert "Plan & budget" module 16 px too wide
at phone width: a toolbar button could not wrap. Honest note: PR #97 was merged before that CI result was read;
this fix makes toolbars and buttons wrap, and a new test checks every module (expert ones too) at 330 px, narrower
than the 390 px phone test, so font differences cannot break it again.
