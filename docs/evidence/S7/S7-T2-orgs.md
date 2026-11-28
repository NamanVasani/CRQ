# S7-T2 evidence: organisations and roles

**Date:** 28 November 2026 · **Branch:** `s7-t2-orgs`

## What was built

- **Migration 0013** (working downgrade): tables `orgs`, `memberships` (user + org + role) and
  `invites`; `org_id` on `assets`, `assessments` (plain `ADD COLUMN`, so frozen snapshots keep their
  rows and their no-change triggers) and `user_sessions` (the org a browser looks at);
  `risk_settings` now keyed by `(org_id, key)`. Existing data, settings, snapshots and accounts all
  go to **organisation 1** ("Evergreen Infotech Solutions"; the owner can rename it).
- **Every query is filtered by the user's organisation.** Each route starts with
  `need(request, role)` (`app/auth/scope.py`), which gives the org id; dashboard, inventory, CSV
  import, questionnaire, software table, catalogue suggestions, quality panel, findings, λ, scenarios,
  controls, explain, snapshots and the WebSocket all read and write only that org. Another org's id
  answers **404 "not found"**, the same as an id that doesn't exist.
- **Fail closed:** the database layer refuses to save an asset, snapshot or setting without an org.
- **Roles:** owner (everything, incl. people) · analyst (change data) · viewer (read only). Viewers are
  refused in the login gate for every change (403) and again in each route.
- **Live updates per org:** each browser gets only its own org's dashboard. Before every push the
  browser's session is checked again: a logged-out or removed person stops receiving data at once.
- **Several orgs per person** (a CA firm with many clients): create an org, switch between yours.
- **Invites:** an owner makes a one-time code for one role, valid 7 days; only its SHA-256 is stored.
  With a code, a new person can create an account even though sign-up is closed.
- **Safe owners:** the last owner can't be removed or demoted.
- **UI:** organisation switcher and role in the top bar; a "People" card for owners (roles, remove,
  invite code, new organisation); an invite-code box on the login page.

## Tests (`tests/test_isolation.py`, 14 tests, + 1 browser test, + 1 migration test)

```
test_isolation_dashboards_show_only_their_own_org
test_isolation_org_b_never_sees_org_a_on_any_get_route      (every GET API route, with A's real ids)
test_isolation_org_a_cannot_see_org_b_either
test_isolation_another_orgs_ids_are_not_found_and_unchanged (edit / delete / λ / software of A by B → 404, A unchanged)
test_isolation_settings_and_snapshots_are_per_org
test_isolation_same_asset_name_in_two_orgs_and_csv_import
test_isolation_websocket_sends_only_your_org
test_isolation_live_push_is_per_org_and_drops_removed_members
test_isolation_viewer_can_read_but_never_change             (every change route → 403)
test_isolation_analyst_edits_data_but_not_people
test_isolation_invites_work_once_and_are_stored_as_fingerprints
test_isolation_last_owner_stays_and_removed_member_loses_access_at_once
test_isolation_switching_orgs_only_to_your_own
test_isolation_data_without_an_org_is_refused
test_browser_isolation_owner_sees_people_and_makes_an_invite (real browser, port 0)
test_migration_0013_puts_existing_data_in_org_1_and_keeps_snapshots_frozen
```

The "any GET route" test fills every `{id}` in the app's own route list with org A's real asset,
finding and snapshot ids, calls it as org B, and searches each answer for any of A's asset ids,
asset names, software names or CVEs. Nothing of A's appears. Existing tests now call routes as the
owner of organisation 1 (`tests/fake_request.py`).

## Honest limits (written down)

- Threat data (EPSS, KEV, NVD ranges), the feed status and the refresh job list are **shared**:
  they are public data, not customer data.
- The software dictionary (vendor + product + version) is shared so a program is stored once; it
  holds no customer data. Lists and suggestions show only software on the org's own assets. The
  hand-typed CVE lists of the original demo data live on that shared row: another org typing the
  exact same program and version would also see those CVEs (they are facts about that version).
- Demo mode's simulated events are written for the demo company (organisation 1) only.

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m pytest -v -k isolation   # org A can never see org B
```

**Understand it:** what would happen to CRQ as a business if one client saw another's data?
(It would be a data breach of customer secrets: their systems, weaknesses and ₹ losses. Customers
would leave, it could break India's DPDP Act and contracts, and trust would be gone for good.
That is why isolation is checked on every route, not just the main screens.)
