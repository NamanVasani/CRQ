# S7-T7 evidence: backup and restore

**Date:** 28 November 2026 · **Branch:** `s7-t7-backup`

## What was built

- **`app/backup.py`**, one command each (free, nothing to install):
  ```sh
  .venv/bin/python -m app.backup create            # a backup now (keeps the newest 7)
  .venv/bin/python -m app.backup list              # backups, newest first, with their last drill
  .venv/bin/python -m app.backup drill [FILE]      # restore drill ON A COPY (default: newest backup)
  .venv/bin/python -m app.backup restore FILE NEW  # restore into a NEW file only
  ```
  - **create** uses SQLite's own online **backup API**: a consistent copy even while CRQ runs. A
    **manifest** (.json next to it) records, per table, the row count and a SHA-256 fingerprint of
    every row, the integrity check and the database version (migration).
  - **rotation** keeps the newest 7 `crq-*.db` backups in the folder; nothing else is deleted.
  - **drill** restores the backup into a temporary copy, runs SQLite's integrity check and compares
    every table with the manifest. The backup and the live database are never changed.
  - **restore** never writes over an existing file (so never over the live database). To switch:
    stop CRQ, move the old database aside, put the restored file in its place, start CRQ.
- Backups go to **`data/crq-backups/`** (git-ignored; `CRQ_BACKUP_DIR` in .env to change). The
  project's own `backups/` folder is never used or touched. Nothing is uploaded anywhere.
- **On the screen** (People card): "Make a backup now". Every backup made there is drilled at once;
  the list shows "restore drill OK ✓". A backup holds **every** organisation, so only owners of the
  first organisation (the installation owner) see this; other owners, analysts and viewers get 403.

## Restore drill (temporary database with the demo data; the real evergreen.db was not used)

```
$ python -m app.backup create
Backup made: <temp>/bk/crq-20261128-125055.db (16 tables, integrity ok)

$ python -m app.backup drill
Restore drill of crq-20261128-125055.db on a temporary copy: PASSED
  alembic_version             1 rows
  assessments                 0 rows
  asset_software             12 rows
  assets                     11 rows
  cve_intel                   0 rows
  feed_status                 0 rows
  findings                    0 rows
  invites                     0 rows
  jobs                        0 rows
  memberships                 0 rows
  orgs                        1 rows
  risk_settings               0 rows
  software                   12 rows
  user_sessions               0 rows
  users                       0 rows
  vuln_ranges                 0 rows

$ python -m app.backup list
crq-20261128-125055.db     163,840 bytes  drill OK 2026-11-28T12:50

$ python -m app.backup restore <backup> restored.db
Restored to <temp>/restored.db: checked OK
To use it: stop CRQ, move the old database aside, put this file in its place, start CRQ.
```

## Tests (`tests/test_backup.py`, 7 tests, + 1 browser test)

- drill on a copy passes, every table matches, the backup file is byte-for-byte unchanged;
- a backup is a point-in-time copy (deleting an asset afterwards doesn't change it);
- the drill **catches** a tampered backup (fingerprint DIFFERENT) and a corrupted file (error);
- rotation keeps exactly the newest 7 and never deletes other files;
- restore into a new file gives identical tables; refuses an existing file and the live database;
- the command line; tests always write backups into a temporary folder (never data/ or backups/);
- API: installation owner only; a file name like `../../evergreen.db` is refused;
- browser: "Make a backup now" → drilled and listed.

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m app.backup create
.venv/bin/python -m app.backup drill      # compare the table counts with the dashboard
```

**Understand it:** why is a backup that was never restored "not a backup yet"?
(A backup can be empty, half-written, corrupted or missing a table, and you only find out when you
need it, which is the worst moment. Restoring it on a copy and comparing every table proves the
data can really come back.)
