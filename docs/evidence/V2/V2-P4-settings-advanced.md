# V2-P4: Settings, Advanced view and clean-up

## In plain words

**What the task is:** one place for account and team settings, and hide the expert screens by default so a small
business owner only sees the 7 plain modules, while experts can still switch the detailed maths back on.

**What I did:**

- **Settings** (`#settings`, menu item 7; the top-bar "Settings" button opens it):
  - **Advanced view** switch, **off by default**, remembered in this browser (`localStorage`, no database change).
    When on, the menu shows the expert modules again (My assets with CPE/vendor matching, Weaknesses found with CVE
    lists, Money at risk with P50/P95/λ, loss curve, tornado and scenarios, My protections with factors, Plan &
    budget, History & reports with snapshots, Audit log, Glossary), the technical cards on the Alerts page, the
    "Expert report" and "Glossary" top-bar buttons and the ⓘ glossary links. Nothing is deleted when it is off.
    Opening an expert address while it is off (e.g. `#money`) shows Settings with a plain note instead.
  - **Your password**: a "Change password" button using the existing `POST /api/auth/password` (current password
    required, the two new ones must match; wrong current password refused in plain words; other sessions end).
  - **Two-factor log-in (2FA)**, **People in this organisation** (owners: roles, invites, backups) and
    **Where should alerts reach you?** (e-mail / Telegram): the existing cards, moved here unchanged (same code).
  - **Download your data**: inventory, ₹ results and findings as CSV / JSON, and the 1-page summary.
- **Clean-up:** the old "Team & security" module now holds only the **Audit log** (Advanced view); the Getting
  started list points to the new places (Reports & Compliance, Settings); the top bar shows "Summary" and "Settings";
  unused Start-here styles removed; the user guide ([docs/USER_GUIDE.md](../../USER_GUIDE.md)) describes the 7
  modules and the Advanced view.
- No API changed or added in this part; **no database change**.

**Tools used (explained simply):**

- **localStorage**: a small memory inside the browser for "Advanced view on/off" (₹0, nothing sent to the server).
- **CSS** `body:not(.advanced) .advanced-only { display: none }`: one rule that hides every expert part while the
  switch is off; the page code only adds or removes the word `advanced` on the page.
- **Plain JavaScript** (`app/web/static/js/settings.js`), **pytest** + **Playwright**, **ruff**: as before.

## Tests

- `tests/test_browser.py` (+2): the Advanced view is off by default (only the 7 customer modules in the menu, expert
  address → Settings note, KEV card hidden), switching it on shows every expert module and the maths again and is
  remembered after a reload, switching it off hides them; the Change password button refuses different new
  passwords and a wrong current one, changes it, and the new password logs in.
- Updated: the test helper switches the Advanced view on before opening an expert module; people/invites and
  backups are opened from Settings; `#security` now opens Settings; the keyboard test uses the Action Plan; the
  checklist test saves today's check in Reports & Compliance.

## Screenshots

| What | Screenshot |
|---|---|
| Settings (Advanced view off) | ![Settings](V2-P4-settings.png) |
| Advanced view on (expert modules back in the menu) | ![Advanced](V2-P4-advanced-on.png) |
