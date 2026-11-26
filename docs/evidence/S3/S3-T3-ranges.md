# S3-T3 evidence: load affected version ranges

**Date:** 27 November 2026 · **Branch:** `s3-t3-version-ranges`

## What was built

- **Migration 0007:** a new `vuln_ranges` table (indexed by CVE and product). One CVE can have many rows. Each row has:
  `product` (`cpe:2.3:a:apache:log4j` for NVD, `osv:<ecosystem>:<package>` for OSV), either `version_exact` **or** a range (`version_start`, `start_including`, `version_end`, `end_including`), `all_versions`, `condition`, `source`, `record_id`, `data_date` (when the source last changed it) and `loaded_at`.
- **`app/intel/ranges.py`:**
  - `parse_nvd`: reads NVD's CPE match rules. Only rules marked *vulnerable* are kept. Rules inside an **AND** configuration ("only when running on …") get a `condition`, so the matcher can at most say "possibly". A `*` version without bounds = every version. A `-` version (no version) is skipped.
  - `parse_osv`: reads OSV events: `introduced` (start, including; `0` = from the first), `fixed` (end, excluding), `last_affected` (end, including), or an explicit version list. Git commit ranges are skipped.
  - `load_nvd` / `load_osv` replace a record's old rows, so loading twice never duplicates.
  - `describe(row)` writes a range in plain words, for the evidence screen (S3-T6).
- **Daily refresh step "ranges"** (runs before "scores"): for each inventory product with a known NVD name (via the catalogue for now; S3-T5 widens this), downloads all its CVEs through the S3-T1 adapter (cached) and loads the ranges. Problems are recorded in the job's reason.

## Log4Shell (CVE-2021-44228) from the recorded NVD answer

| Product | Range |
|---|---|
| cpe:2.3:a:apache:log4j | from 2.0.1 (including) up to 2.3.1 (excluding) |
| cpe:2.3:a:apache:log4j | from 2.4.0 (including) up to 2.12.2 (excluding) |
| cpe:2.3:a:apache:log4j | from 2.13.0 (including) up to 2.15.0 (excluding) |
| cpe:2.3:a:apache:log4j | exactly 2.0, 2.0-beta9, 2.0-rc1, 2.0-rc2 |

So the fixed releases **2.3.1** and **2.12.2** sit in the gaps. OSV's record for `log4j-core` (Maven) gives the same three ranges (`2.0-beta9`→`2.3.1`, `2.4`→`2.12.2`, `2.13.0`→`2.15.0`).

**"Including" vs "excluding":** "up to 2.15.0 excluding" means 2.15.0 itself is safe (the fix); "including" would mean 2.15.0 is still affected.

## Checks

```
.venv/bin/python -m pytest -v -k ranges   → 9 passed (8 in tests/test_ranges.py + migration 0007)
.venv/bin/python -m pytest -q             → 156 passed
```
