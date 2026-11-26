# S3-T7 evidence: OS-package handling (backports)

**Date:** 27 November 2026 · **Branch:** `s3-t7-os-packages`

## What was built

`app/intel/distro.py`, used by the findings builder (S3-T6):

- **Recognise distro packages:** "1.1.1f-1ubuntu2.12" (Ubuntu), "1:1.1.1n-0+deb11u5" (Debian), "1.1.1k-7.el8_6" (Red Hat), also Fedora and Amazon Linux. The **upstream** part ("1.1.1f") is what NVD's ranges talk about.
- **Rules:**
  1. Upstream clearly outside every NVD range → `not_affected` (a backport only removes bugs).
  2. Upstream inside a range → **`possibly_affected`**: the distribution may have backported the fix.
  3. …unless a **distribution advisory** settles it. CRQ reads Ubuntu and Debian advisories from OSV.dev (free). Installed package older than the distro's fixed package → `affected`; same or newer → `not_affected` ("already has the fix (backport)").
  4. Blank / "I don't know" versions stay `unknown`, as always.
- The advisory must match the **release** the asset runs (from its Ubuntu / Debian software row, e.g. Ubuntu 20.04 → OSV `Ubuntu:20.04:LTS`). No OS row, another release, or Red Hat (advisories not loaded yet) → stays `possibly_affected`.
- **Package versions are compared like Debian's own tool (dpkg):** epochs (`1:`), `~` before everything (`1.0~rc1` < `1.0`), and numbers as numbers (`ubuntu2.9` < `ubuntu2.12`).
- **Daily refresh step "advisories"** (between "ranges" and "scores"): downloads, through the S3-T1 adapter with cache, the OSV advisories for each (release, package) pair found in the inventory and loads their package ranges (S3-T3).
- A finding decided by an advisory names it in its evidence: source "NVD + UBUNTU-CVE-2022-0778 (OSV)".

## The backport fixture (recorded real data)

CVE-2022-0778 (OpenSSL infinite loop). NVD: affected 1.1.0 up to 1.1.1n (excluding). Ubuntu 20.04 fixed it in package `1.1.1f-1ubuntu2.12` without changing the upstream version.

| Server | openssl package | Advisory loaded? | Label |
|---|---|---|---|
| Ubuntu 20.04 | 1.1.1f-1ubuntu2.12 | no | **possibly_affected** (the backport fixture) |
| Ubuntu 20.04 | 1.1.1f-1ubuntu2.12 | yes | not_affected (fixed by backport) |
| Ubuntu 20.04 | 1.1.1f-1ubuntu2.11 | yes | affected (older than the fixed package) |
| Ubuntu 18.04 | 1.1.1f-1ubuntu2.12 | 20.04 advisory only | possibly_affected |
| Red Hat 8 | 1.1.1k-7.el8_6 | n/a | possibly_affected |
| Debian 11 | 1:1.1.1n-0+deb11u5 | not needed | not_affected (upstream 1.1.1n is outside) |
| self-built | 1.1.1f | n/a | affected (no backports) |

**Why "possibly affected" is more honest than "affected" here:** the main version number says "old", but the distribution may have quietly fixed it. Saying "affected" could be a false alarm; saying "not affected" could be false comfort. "Possibly" tells the truth: check the distribution's advisory.

## Checks

```
.venv/bin/python -m pytest -v -k backport   → 22 passed
.venv/bin/python -m pytest -q               → 248 passed
```
