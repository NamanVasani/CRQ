# S2-T3 evidence: inventory screens (add / edit / delete)

**Date:** 26 November 2026 · **Branch:** `s2-t3-inventory-screens`

## What was built

- **Inventory card** on the dashboard:
  - a table of every asset, with its software, ₹ loss range (low · likely · high), source label, and **Edit** / **Delete** buttons,
  - **+ Add asset**, which opens a form with software rows you can add or remove.
- **API:**
  - `GET /api/inventory`
  - `POST /api/inventory/assets`
  - `PUT /api/inventory/assets/{id}`
  - `DELETE /api/inventory/assets/{id}`
- **Same rules as the CSV import:** `app/inventory/editing.py` calls the same `validate_asset` / `validate_software` from S2-T2. Errors block the save; warnings are shown after saving.
- **Saving:**
  - New assets are labelled `manual`. Editing keeps the original label, so a self-reported asset stays self-reported.
  - Risk is recalculated straight after every add, edit or delete, and the dashboard's risk table refreshes at once.
- **Delete** asks for confirmation first. It removes only that asset's links; software shared with other assets stays.

## Checks

```
.venv/bin/python -m pytest -v -k browser   → test_browser_add_edit_delete_asset PASSED
.venv/bin/python -m pytest -q              → 104 passed
```

The browser test, step by step:
1. A hidden Chromium opens the real page.
2. It adds "Reception PC" with Microsoft Windows 11 23H2 and ₹50,000 · ₹1,00,000 · ₹4,00,000. The asset appears, and the risk table says "12 assets".
3. It tries an impossible edit and sees the error; nothing is saved.
4. It renames the asset.
5. It deletes the asset and confirms; it is gone.

The test runs on a temporary database and a free port (port 0, allowed for isolated tests), with no internet.

**Playwright** (free, Microsoft) was added to `requirements-dev.txt`. One-time browser download: `.venv/bin/python -m playwright install chromium`. If Chromium is missing, the test is skipped with that instruction.

## Screenshots

![Inventory list](S2-T3-inventory-list.png)

![Form error](S2-T3-form-error.png)

## Answer to "Understand it"

**Why the same validation code:** if the screen and the CSV used separate rules, one day they would disagree. Something refused in a CSV could then sneak in through the form and break the maths. With one shared rulebook, a fix is made once and applies to both.
