# S3-T1 evidence: feed adapters with cache

**Date:** 27 November 2026 · **Branch:** `s3-t1-feed-adapters`

## What was built

`app/intel/adapters.py`: one small adapter per free public source.

| Adapter | Source | "Date of the data" (source_date) |
|---|---|---|
| `nvd_cve(cve)`, `nvd_product(cpe)` | NVD API 2.0 | newest `lastModified` of the CVEs |
| `osv_vuln(id)`, `osv_query(ecosystem, package)` | OSV.dev | the record's `modified` |
| `epss(cves)` | FIRST EPSS | the score `date` |
| `kev()` | CISA KEV | the catalogue's `dateReleased` |

Every adapter:
- **Caches** each successful download in `data/feeds/<source>/` (already ignored by Git) with `fetched_at` and `source_date`.
- **Works offline:** when a download fails, it returns the saved copy (`from_cache=True`), with its dates and the error. With no saved copy it raises a clear `FeedError`.
- **Backs off politely:** on 429 / 5xx / network errors it waits and tries again (service's `Retry-After` first, else 2 s, 4 s, 8 s; at most 4 tries). NVD product pages are asked 6 s apart (0.6 s with a key).
- **NVD API key is optional**, read only from the `NVD_API_KEY` environment variable (e.g. `.env`). Nothing secret is in Git.

The existing risk refresh (`app/intel/feeds.py`) now downloads through these adapters. A source that only answered from the cache still counts as **failed**, so "last updated" never looks fresh by mistake (R05 stays fixed).
The dashboard's feed chips now also show **"saved copy dated …"**, and `/health/feeds` gives each source a `cache` block with both dates.

## Recorded answers (no internet in tests)

`tests/fixtures/feeds/`: real answers recorded on 27 Nov 2026, trimmed to stay small:
`nvd_log4shell.json` (CVE-2021-44228), `nvd_openssl.json` (CVE-2022-0778), `osv_log4shell.json` (GHSA-jfh8-c2jp-5v3q),
`osv_ubuntu_openssl.json` (UBUNTU-CVE-2022-0778, Ubuntu 20.04/22.04 only), `epss.json`, `kev.json` (3 entries kept).

`tests/conftest.py` now blocks the internet for **every** test and puts the cache in a temporary folder.

## Checks

```
.venv/bin/python -m pytest -v -k feeds   → 15 passed (11 new in tests/test_feeds.py)
.venv/bin/python -m pytest -q            → 140 passed
```

New tests: KEV / EPSS / NVD / OSV read from recordings with their data dates; API key only from the environment; NVD paging with a 6 s pause; back-off honours Retry-After then doubles; gives up after 4 tries with a clear error; offline uses the cache with the same data and dates; a cached-only answer is not reported as fresh; the dashboard shows the cache date.

## Waiting for Naman

- **Wi-Fi-off check:** after restarting CRQ on 8002 once with internet (so the cache fills), turn Wi-Fi off and refresh: the chips show "last refresh failed · saved copy dated …".
- **Optional:** a free NVD API key (nvd.nist.gov/developers/request-an-api-key) in `.env` as `NVD_API_KEY=...`. Not needed; without it CRQ just waits longer between NVD pages.
