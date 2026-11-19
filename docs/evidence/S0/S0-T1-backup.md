# S0-T1 · Back up the original — evidence

- **Date:** 2026-11-19
- **Location:** `backups/2026-11-19-original/` (git-ignored, stays on this Mac only)
- **Contents:**
  - `evergreen.db`: consistent copy made with the SQLite `.backup` command
  - `evergreen.exact-copy.db`: byte-for-byte copy, safe because the app was not running
  - `source/`: every source and doc file (no `.venv`, no caches)
  - `SHA256SUMS.txt`: a hash for every file above

## Checks

| Check | Expected | Actual |
|---|---|---|
| `PRAGMA integrity_check` on the backup DB | ok | ok ✅ |
| Asset rows | 11 | 11 ✅ |
| CVE intel rows | 5 | 5 ✅ |
| Hash mismatches (`shasum -a 256 -c SHA256SUMS.txt`) | 0 | 0 ✅ |
| Exact copy hash = original hash | same | same ✅ |
| Restore drill: copy the backup to a temp folder, run `test_risk.py` + `test_local_port.py` | pass | pass ✅ |

Note: the `.backup` file has a different hash from the original. That's normal, because SQLite rewrites the pages. The content is identical, as the integrity check and counts show.

## How to restore

```sh
cd ~/Desktop/PROJECT/CRQ
cp backups/2026-11-19-original/evergreen.exact-copy.db evergreen.db
```

**Limitation:** this backup is on the same disk. If the Mac's disk fails, it's lost too. Copy the folder to a pen drive or external disk when one is available.
