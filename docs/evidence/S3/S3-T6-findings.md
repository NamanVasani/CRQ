# S3-T6 evidence: findings with evidence

**Date:** 27 November 2026 · **Branch:** `s3-t6-findings`

## What was built

- **Migration 0008:** a new `findings` table: one row per **asset × software × CVE** with its `label` and evidence: `reason` (why this label), `version` (as compared), `product` (NVD name), `name_match` (how the typed name was recognised), `ranges` (every affected range in words), `source`, `data_date` and `created_at`. Deleting an asset or software removes its findings.
- **`app/intel/findings.py` — `build_findings(db)`:** name matcher (S3-T5) → NVD product → stored ranges (S3-T3) grouped by CVE → version matcher (S3-T4). Matching runs **once per software row**; every asset using it gets the finding.
  - "I don't know" / missing version → `unknown` ("… this is not the same as safe").
  - Self-reported asset → rough version → at most `possibly_affected`.
  - Software that can't be checked gets **no fake findings** but a plain status: *not recognised*, *cloud service* (provider patches it), *no NVD name*, or *no range data downloaded yet*.
  - Findings are rebuilt (locally, no internet) after every refresh and every inventory change, so editing a version changes its label at once.
- **Risk maths switch:** `asset_cves` now uses findings labelled `affected` or `possibly_affected` for software CRQ has checked. `unknown` findings are listed as "not assessed", never counted as zero or as safe. Software not checked yet keeps its hand-typed `known_cves`, so nothing disappears silently before the first download.
- **API:** `GET /api/findings` (counts, findings worst-first, `not_affected` hidden unless `include_not_affected=true`, and each software item's check status) and `GET /api/findings/{id}` (404 when missing).
- **Dashboard:** a new **Findings** card (new file `static/js/findings.js`, no outside library): counts per label, a table of findings with coloured labels, and **click a row → evidence panel**. A fold-out lists software CRQ can't check yet, with the reason.
- **Data-quality panel:** new counts "unconfirmed CVE match(es) (possibly / unknown)" and "software item(s) not checked for CVEs".

## Screenshot

![Findings card with the evidence of Log4Shell on the portal](S3-T6-findings.png)

*Temporary test database with the recorded Log4Shell ranges loaded. Clicking the finding shows why it is "Affected": 2.14.1 is inside 2.13.0 (including) – 2.15.0 (excluding), the name match, the NVD product, all ranges, the source and the data date.*

**Why an auditor cares more about the evidence than the label:** a label alone is just a claim. The evidence (which range, which source, which date, how the name was matched) lets anyone check it, spot a mistake, and see how old the data was.

## Checks

```
.venv/bin/python -m pytest -v -k findings   → 8 passed (7 in tests/test_findings.py + migration 0008)
.venv/bin/python -m pytest -v -k browser    → 5 passed (incl. clicking a finding to see its evidence)
.venv/bin/python -m pytest -q               → 226 passed
```

## Waiting for Naman

- After restarting CRQ on 8002 (with internet, so the daily refresh downloads the ranges), click a finding in the browser and read its evidence. The first run downloads every inventory product's CVEs from NVD; without an API key that takes a few minutes (NVD asks for 6 s between pages).
