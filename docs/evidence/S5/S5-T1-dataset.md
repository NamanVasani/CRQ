# S5-T1 evidence: the CVE + KEV + EPSS dataset

**Date:** 28 November 2026 · **Branch:** `s5-t1-dataset`

## What was built

- **`ml/download.py`**: `python -m ml.download` downloads the raw public files into `ml/data/raw/` (ignored by Git). Free sources only, no account and no key:
  - NVD yearly CVE feeds (JSON 2.0), 2002 to 2026: 25 files
  - the CISA KEV catalogue (JSON): 1 file
  - FIRST EPSS scores: **one snapshot per month** (the 1st), May 2021 to November 2026: 67 files.
    The 2024-12-01 file does not exist on the server (HTTP 403), so the script used **2024-12-02** instead.
  - It skips files it already has, except the current NVD year and KEV (they change daily), and retries a file 3 times.
- **`ml/build_dataset.py`**: `python -m ml.build_dataset` (add `--download` to fetch first) turns the raw files into 3 tables in `ml/data/processed/` (ignored by Git):

| File | One row per | Rows |
|---|---|---|
| `cves.parquet` | CVE | 413,855 |
| `epss_monthly.parquet` | monthly EPSS snapshot (KEV vs non-KEV summary) | 67 |
| `epss_kev_history.parquet` | (KEV CVE, month) | EPSS of each KEV CVE every month |

- **Tests:** `tests/test_ml_dataset.py` (11 tests) build from tiny hand-made raw files in a temporary folder. No network, no real data.
- **New dev packages** (free, in `requirements-dev.txt`): pandas, pyarrow (Parquet), matplotlib (charts), nbformat (notebook files).

## The build output (28 Nov 2026)

```
NVD records read:     433,082 (rejected and left out: 19,227)
Rows in cves.parquet: 413,855 (one per CVE)
Published from 1988-10-01 to 2026-11-27
KEV entries: 1,808 (catalog 2026.11.27); matched to NVD rows: 1,806; not in NVD: 2
EPSS monthly snapshots: 67 (latest 2026-11-01)
Rows with EPSS: 398,763 · with CVSS: 409,429 · with a CWE: 352,184
```

Build time: about 3.5 minutes on the M-series Mac. The same raw files always give the same tables (tested).

## Rules used when building (so every number can be explained)

| Column | Rule |
|---|---|
| `published`, `year` | NVD publication date (day only) |
| `cvss_*` | Newest CVSS version present: 3.1, then 3.0, then 4.0, then 2.0. NVD's own ("Primary") score wins over a vendor's. 4,426 CVEs have no score at all. |
| `cwe`, `cwe_all` | Real `CWE-n` ids only. `NVD-CWE-Other` / `NVD-CWE-noinfo` are placeholders, not weakness types, so they count as empty. |
| `nvd_vendor`, `nvd_product` | From the first CPE in NVD's configuration (empty when NVD has not analysed the CVE yet) |
| `in_kev`, `kev_*`, `days_to_kev` | Joined from KEV by CVE id. `days_to_kev` = KEV date added − NVD published |
| `epss_latest` | Score in the newest monthly snapshot (2026-11-01) |
| `epss_first_date` | First monthly snapshot that scored the CVE |
| Rejected CVEs | Left out (19,227): they are withdrawn ids, not real holes |

## Things to know (honest notes for the analysis)

- **CVSS versions are mixed:** 3.1 = 284,075, 2.0 = 72,397, 3.0 = 43,534, 4.0 = 9,423, none = 4,426. Old CVEs only have CVSS 2.
- **2026 is a part year** (up to 27 Nov).
- **2 KEV entries are not in the NVD feed** (`CVE-2026-120705`, `CVE-2026-129243`): too new for the feed. They are left out of the table.
- **Some `days_to_kev` are negative** (lowest −290): CISA listed the CVE before NVD published it. Kept as is; S5-T2 explains it.
- **KEV started in November 2021** and added hundreds of old CVEs at once, so "days to KEV" for older CVEs measures the catalogue's start, not attacker speed. S5-T2 handles this.
- **EPSS files before March 2022 have no model version line**; EPSS changed model in 2022, 2023 and later, which moves scores (S5-T2, question 6).
- NVD's `vuln_status` shows the NVD backlog: 65,791 "Deferred" and 12,927 "Awaiting Analysis", so many recent CVEs have no CPE vendor yet. For exploited CVEs we use KEV's own vendor name.

## Your check (Naman) ⏳ waiting for you

```sh
.venv/bin/python -m ml.build_dataset     # prints row count and date range
```

(If `ml/data/raw/` is empty on your Mac, run `.venv/bin/python -m ml.build_dataset --download` once: about 330 MB and 10 minutes.)

**Understand it:** why is "one row per CVE" easier to analyse than three separate files?
