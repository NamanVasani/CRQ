# S3-T4 evidence: version matcher

**Date:** 27 November 2026 · **Branch:** `s3-t4-version-matcher`

## What was built

`app/intel/versions.py`:
- **`parse` / `compare`:** versions are split into parts and compared part by part, never as text.
  - Numbers compare as numbers: 2.9 < 2.10, 3.0.2 < 3.0.10.
  - Pre-release words come **before** the release: 2.0-beta9 < 2.0-rc1 < 2.0.
  - Patch letters come **after** it, as in OpenSSL: 1.1.1 < 1.1.1a < 1.1.1n < 1.1.2, and 1.0.2zc < 1.0.2zd.
  - Trailing zeros don't matter: 2.4 = 2.4.0.
- **`match_range(version, range)`** and **`match_cve(version, ranges)`** give one of the 4 labels **and a reason in words** (e.g. "2.14.1 is inside from 2.13.0 (including) up to 2.15.0 (excluding)").
  - Any range affected → `affected`; else any possibly → `possibly_affected`; else any unknown → `unknown`; only when every range is clearly outside → `not_affected`.
  - **Unknown, never safe:** no version, `cloud` / `managed` / `latest`, a version that can't be read ("Spring 2026"), a range bound that can't be read, or no range data → `unknown`.
  - **Rough versions** ("5", "2019 CU8", "23H2", or anything self-reported) stand for a whole line of releases (e.g. "5" = 5.0 up to 6.0). If that line touches a bad range → `possibly_affected`; if the whole line is outside → `not_affected`.
  - A range that only applies together with another product (NVD AND rule, S3-T3) → at most `possibly_affected`.

## The test table (41 known cases)

Ranges come from the recorded real NVD answers for Log4Shell and OpenSSL CVE-2022-0778, plus hand-written edge cases. Some rows:

| Software | Version | CVE / range | Expected |
|---|---|---|---|
| Log4j | 2.14.1 | CVE-2021-44228 | affected |
| Log4j | 2.17.1 | CVE-2021-44228 | not_affected |
| Log4j | 2.12.2 | CVE-2021-44228 | not_affected (fixed release inside the old range) |
| Log4j | (blank) | CVE-2021-44228 | unknown |
| Log4j | 2.15.0 | CVE-2021-44228 | not_affected (end excluding) |
| Log4j | 2.0-beta9 | CVE-2021-44228 | affected (listed version) |
| Log4j | 2 | CVE-2021-44228 | possibly_affected (rough) |
| Log4j | cloud | CVE-2021-44228 | unknown |
| OpenSSL | 1.1.1m / 1.1.1n | CVE-2022-0778 | affected / not_affected |
| OpenSSL | 3.0.10 | CVE-2022-0778 | not_affected ("10" < "2" as text, but 10 > 2) |
| Tool | 3.1 | up to 3.1 including | affected |
| Exchange | 2019 CU8 | exactly 2019 cumulative update 8 | possibly_affected |

Full list: `CASES` in `tests/test_version_matcher.py`.

**Why "2.9" vs "2.10" as text is wrong:** text is compared letter by letter, and "9" > "1", so "2.9" would look newer than "2.10". Split into numbers, 9 < 10.

## Checks

```
.venv/bin/python -m pytest -v -k version   → 67 passed (54 in tests/test_version_matcher.py: 41 table cases + order, zeros, self-reported, "nothing unknown is safe", labels)
.venv/bin/python -m pytest -q              → 210 passed
```
