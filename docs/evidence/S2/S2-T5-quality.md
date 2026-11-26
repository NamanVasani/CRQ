# S2-T5 evidence: data-quality panel (coverage %)

**Date:** 26 November 2026 · **Branch:** `s2-t5-quality-panel`

## The rule

An asset is **complete** when it has:
1. a loss estimate,
2. at least one software item, and
3. a version for every software item.

**Coverage % = complete assets ÷ all assets.**

The panel also shows:
- software items without a version,
- assets without a loss estimate,
- assets with no software,
- the number of self-reported assets,
- a "What to fill in next" list (the first 8, with an honest "… and N more").

Unconfirmed CVE matches join the panel in Stage 3, when automatic matching arrives.

## Where it is

- **On the dashboard:** at the top, right under the threat-data freshness card and above the ₹ figures. Risk numbers are never shown without their completeness. The coloured bar is green at 90% or more, amber at 60% or more, and red below that. The panel updates straight after every import, edit, delete or questionnaire answer.
- **In code:**
  - API: `GET /api/inventory/quality`
  - rule: `app/inventory/quality.py`

## Checks

```
.venv/bin/python -m pytest -v -k quality   → 4 passed
.venv/bin/python -m pytest -q              → 115 passed
```

`test_quality_numbers_match_a_known_inventory` starts from the 11 Evergreen assets and adds 4 assets with known gaps. It expects these exact numbers:
- 15 assets, 12 complete, **coverage 80%**,
- 3 software items without a version,
- 2 assets without a loss estimate,
- 1 asset without software,
- 2 self-reported,
- the exact to-do list.

The browser test sees the panel change from **Coverage 100%** to **Coverage 92%** after one questionnaire answer, which adds an asset without a loss estimate.

## Screenshots

After answering the questionnaire (Tally: don't know version · Windows 10 · AnyDesk):

![Questionnaire](S2-T4-questionnaire.png)

![Quality panel](S2-T5-quality.png)

## Answer to "Understand it"

**Why "78% complete" is more honest than the risk number alone:** the ₹ total only covers what CRQ knows about. An asset with no loss estimate counts as ₹0, and software with no version can't be matched to CVEs. Without the coverage figure, a half-filled inventory would look like a low-risk company. With it, the customer sees that the number is incomplete, and what to fill in to make it better.
