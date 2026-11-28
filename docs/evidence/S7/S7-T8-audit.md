# S7-T8 evidence: audit log

**Date:** 28 November 2026 · **Branch:** `s7-t8-audit`

## What was built

- **Migration 0014** (working downgrade): table `audit_log` (when, organisation, user, action, target,
  details as JSON). Two SQLite triggers refuse **UPDATE** and **DELETE**, and the app refuses them too:
  the log can only grow (append-only), like the frozen snapshots.
- **Recorded** (`app/services/audit.py`, written only after the change was saved):
  - inventory: asset add / **edit (each changed field, before → after)** / delete, **CSV import**
    (file, assets, software rows), questionnaire, software add / edit / delete;
  - risk: λ override, scenario change / reset, controls change; snapshot saved; planner options;
  - people: sign-up, **log-in**, org created / renamed, role changed, member removed, invites made /
    cancelled / accepted; **exports downloaded**; backups made (with the drill result).
  - A refused change (e.g. a CSV with errors) changes nothing, so it adds no entry.
- **`GET /api/audit`**: the organisation's own log, newest first; any role may read it (an auditor is
  usually a viewer). There is no route to change or delete entries.
- **UI card** "Audit log": when, who, what, on what, details (e.g. `owner: null → "Meera"`).

## Real run (temporary database; requests sent into the app, no port)

```
edit asset -> 200
CSV import -> 200
2026-11-28T12:58:06  owner@example.in   inventory.import  office.csv                             {"assets": 1, "software_rows": 1, "warnings": 1}
2026-11-28T12:58:06  owner@example.in   asset.edit        Sales CRM (EIS-CRM-01)                 {"changed": {"loss_high_inr": [32672.5, 900000.0], "loss_likely_inr": [13069.0, 900000.0], "owner": [null, "Meera"]}}
2026-11-28T12:58:06  owner@example.in   account.signup    owner@example.in                       {}
DELETE FROM audit_log                            -> refused: the audit log is append-only
UPDATE audit_log SET user_email = 'someone else' -> refused: the audit log is append-only
```

## Tests (`tests/test_audit.py`, 5 tests, + 1 migration test, + 1 browser test)

- an asset edit shows who, when, and exactly the changed field (critical → high);
- import, add, delete, controls, λ override all appear, newest first; a refused import adds nothing;
- append-only: changing or deleting an entry fails in the app **and** in the database; the API has only GET;
- org B's log is empty when org A changes things;
- through the app: sign-up, invite, log-in and export appear; a viewer can read the log;
- migration 0014: the database refuses UPDATE/DELETE; downgrade removes the table and keeps the data;
- browser: edit an asset → the log's first row is "asset.edit … owner: null → "Meera"".

## Your check (Naman) ⏳ waiting for you

Edit an asset, then see the entry in the Audit log card.

**Understand it:** who would ask to see this log? (Hint: auditors.)
(Auditors, the company's management, and anyone investigating an incident: they need to know who
changed a number, when, and from what to what, and they need to trust that nobody quietly edited the
history. That is why the log can only be added to.)
