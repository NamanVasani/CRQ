# Stage 3 guide: threat intel and matching

**Goal:** CRQ answers **"which known weaknesses (CVEs) affect my software?"** automatically and honestly.
**Time:** about 3–4 weeks at 20 hours a week.
**Starts after:** Gate G2 (inventory and data import), passed on 26 Nov 2026.

## Why this stage matters

After Stage 2, CRQ knows what the customer owns, for example "Apache Log4j 2.14.1 on the billing server".
Today the CVE list per software item is still typed by hand (`software.known_cves`). Stage 3 makes CRQ **look it up itself**:

1. download public weakness databases every day (NVD, OSV, EPSS, KEV),
2. read which **versions** each CVE affects (for Log4Shell: from 2.0-beta9 up to, but not including, 2.15.0, **except** the fixed releases 2.3.1 and 2.12.2, so one CVE can have several ranges),
3. compare the customer's version with those ranges,
4. give every match a clear label and show **why**.

> **Analogy:** a medicine recall notice says "batches 100 to 250 are faulty". You check the batch
> number on your own bottle. Stage 3 does exactly that, for software versions.

## The 4 labels (the heart of this stage)

| Label | Meaning |
|---|---|
| `affected` | The version is clearly inside a known bad range |
| `not_affected` | The version is clearly outside every bad range |
| `possibly_affected` | Can't be sure (e.g. Linux distributions patch old versions quietly) |
| `unknown` | Not enough information (no version, or no range data) |

**The key rule:** "unknown" is **never** shown as "safe". Being honest about doubt is better than false comfort.

## What Stage 2 left you (the starting point)

| Stage 2 gave us | What it means for Stage 3 |
|---|---|
| `software` table: vendor, product, version, stored once and shared | Matching runs **once per software row**, and every asset that uses it gets the result |
| `version` can be empty (None = "not known") | Always labelled `unknown`, never `not_affected` |
| `known_cves`: CVE lists typed in by hand, as in the original demo | S3-T6 replaces them with real findings. Until then the risk maths keeps using them |
| The 11 old Evergreen assets have **no vendor** (blank) | The name matcher (S3-T5) must work from the product name alone |
| Self-reported rows have rough versions ("TallyPrime 5", "Windows 10") | A rough version that falls inside a range is labelled `possibly_affected`, not `affected` |
| Cloud services use the version `cloud` (Microsoft 365, Razorpay …) | The provider patches these. They are not version-matched: label them `unknown`, with that reason |
| Local software catalogue (S2-T6) with aliases; rows marked `in_catalogue` | S3-T5 links catalogue entries to NVD product names (CPE); rows typed by hand go through the name matcher |
| Data-quality panel (S2-T5) | S3-T6 adds "unconfirmed matches" (`possibly_affected` + `unknown`) to it |
| Money is in ₹ (₹93.35 per US$ for the old data) | No change; matching doesn't touch money |
| Tests call route functions directly; Playwright drives a hidden browser | Use the same patterns. Feed tests use recorded answers (S3-T1) |

## How we work in this stage

Same as before: Claude explains each step and builds; you run **Your check** and answer **Understand it**.
**One task = one branch → one PR → check → merge → next task.** Short report after every task.

## Golden rules for this stage

1. **Versions are not text.** As text, "2.9" looks bigger than "2.10". Versions are compared part by part.
2. **Nothing unknown is labelled safe.**
3. **Every finding has evidence:** which source, which range, which date, and why that label was chosen.
4. **Works offline from cache.** If the internet is down, CRQ uses the last download and shows its date.
5. **Be polite to free services:** cache, slow down when asked (back-off), and use a free NVD API key, stored in `.env` and never in Git.

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S3-T1 | Feed adapters (NVD, OSV, EPSS, KEV) with cache | Claude builds · you check | ✅ |
| S3-T2 | Daily refresh job | Claude builds · you check | ✅ |
| S3-T3 | Load affected version ranges | Claude builds · you check | ✅ |
| S3-T4 | Version matcher (30+ test cases) | Claude builds · you check | ✅ |
| S3-T5 | Name matcher (vendor/product aliases) | Claude builds · you check | ✅ |
| S3-T6 | Findings with evidence | Claude builds · you check | ✅ |
| S3-T7 | OS-package handling ("possibly") | Claude builds · you check | ✅ |

## New words in this stage

| Word | Meaning |
|---|---|
| **Feed** | A public data source CRQ downloads regularly |
| **OSV.dev** | Google's free database of weaknesses in open-source packages, with exact version ranges |
| **Adapter** | A small piece of code that talks to one feed and turns its answer into CRQ's format |
| **Cache** | A saved copy of the last download, used when offline and to avoid repeat downloads |
| **Back-off** | Waiting longer between tries when a service says "too many requests" |
| **API key** | A free password-like code that lets CRQ ask NVD more often |
| **Version range** | "From 2.0 (including) up to 2.15.0 (excluding)" |
| **CPE** | NVD's standard product name, like `cpe:2.3:a:apache:log4j:2.14.1` |
| **Alias** | Another name for the same product ("MS Office" = "Microsoft Office") |
| **Finding** | One link: this software on this asset × this CVE × a label + evidence |
| **Backport** | A Linux distribution fixing a bug **without** changing the main version number |

---

## S3-T1 · Feed adapters with cache

**What and why.** One adapter per source: NVD, OSV.dev, FIRST EPSS and CISA KEV. Each one:
- saves what it downloads (cache) with the **date of the data**,
- slows down and retries when the service is busy,
- in tests, uses **recorded answers** saved in files, so tests never need the internet.

**Your check**
```sh
.venv/bin/python -m pytest -v -k feeds      # recorded-response tests pass
```
Then turn Wi-Fi off and refresh the dashboard: the data still shows, with its date.

**Understand it**
- Why must tests use recorded answers instead of the real internet?

**Evidence:** `docs/evidence/S3/S3-T1-feeds.md`

---

## S3-T2 · Daily refresh job

**What and why.** A built-in timer (APScheduler, a new free dependency) refreshes every feed once a day. Each run is written to a `jobs` table: start time, end time, result and **reason for failure**.

**Your check**
```sh
.venv/bin/python -m pytest -v -k jobs
```
Open the dashboard and see "last refresh: … · ok" (or the failure reason).

**Understand it**
- Why record failed runs too, not only successful ones?

**Evidence:** `docs/evidence/S3/S3-T2-scheduler.md`

---

## S3-T3 · Load affected version ranges

**What and why.** For every CVE, store which versions are affected in a `vuln_ranges` table (product, from-version, to-version, including/excluding, source).

**Your check**
```sh
.venv/bin/python -m pytest -v -k ranges     # Log4j CVE-2021-44228 has the correct range
```

**Understand it**
- What is the difference between "up to 2.15.0 **including**" and "**excluding**"?

**Evidence:** `docs/evidence/S3/S3-T3-ranges.md`

---

## S3-T4 · Version matcher

**What and why.** Code that decides `affected` / `not_affected` / `possibly_affected` / `unknown` for one version and one range.
Tested on a table of **at least 30 known cases**, for example:

| Software | Version | CVE | Expected |
|---|---|---|---|
| Log4j | 2.14.1 | CVE-2021-44228 | affected |
| Log4j | 2.17.1 | CVE-2021-44228 | not_affected |
| Log4j | 2.12.2 | CVE-2021-44228 | not_affected (a fixed release inside the old range) |
| Log4j | (blank) | CVE-2021-44228 | unknown |

**Your check**
```sh
.venv/bin/python -m pytest -v -k version    # 30+ cases pass
```

**Understand it**
- Why is comparing "2.9" and "2.10" as text wrong?

**Evidence:** `docs/evidence/S3/S3-T4-version-matcher.md`

---

## S3-T5 · Name matcher

**What and why.** Customers write names their own way: "MS Excel", "Microsoft Excel 2019", "excel". The matcher cleans names (lower case, removes extra words) and uses an alias list to find the right product. Rule-based first; an AI upgrade is optional in Stage 8.

**Your check**
```sh
.venv/bin/python -m pytest -v -k names      # correct on a 50-row hand-labelled set
```

**Understand it**
- Which is worse: a wrong match, or no match? Why?

**Evidence:** `docs/evidence/S3/S3-T5-name-matcher.md`

---

## S3-T6 · Findings with evidence

**What and why.** Join everything: asset → software → CVE → label. Store a `findings` row with the evidence (range, source, data date, reason). The dashboard shows it when you click a finding.
The risk maths switches from the hand-typed `known_cves` to findings labelled `affected` or `possibly_affected`. The data-quality panel gains an "unconfirmed matches" count.

**Your check**
```sh
.venv/bin/python -m pytest -v -k findings
```
Click a finding in the browser and read its evidence.

**Understand it**
- Why would an auditor care more about the evidence than the label?

**Evidence:** `docs/evidence/S3/S3-T6-findings.md` (with screenshots)

---

## S3-T7 · OS-package handling

**What and why.** Ubuntu, Debian and Red Hat often fix bugs **without** changing the main version (backports). So "openssl 1.1.1f on Ubuntu" may already be fixed. CRQ labels these `possibly_affected` unless a distribution advisory confirms the status.

**Your check**
```sh
.venv/bin/python -m pytest -v -k backport   # the backport fixture is labelled "possibly"
```

**Understand it**
- Why is "possibly affected" more honest than "affected" here?

**Evidence:** `docs/evidence/S3/S3-T7-os-packages.md`

---

## Gate G3: Stage 3 is complete when ALL are true

- [x] At least **30 version test cases** pass
- [x] Nothing unknown is labelled safe (a test proves it)
- [x] Works **offline from cache**, with data dates visible
- [x] Every finding shows its evidence
- [x] The daily refresh runs and failures show their reason
- [x] The app still starts with `.venv/bin/python run.py` on 127.0.0.1:8002
- [x] Everything is merged through PRs (private repo, no API key in Git)

When all are ticked, say **"Stage 3 done, please verify"**.

**✅ Gate G3 passed on 27 Nov 2026:**
- **Tests:** 248 pass, including 42 version cases and the test that nothing unknown is ever labelled safe.
- **Real data:** `evergreen.db` was backed up to `backups/2026-11-27-before-stage3/`, then migrated from 0003 to 0008 on start.
- **First refresh:** the refresh that runs on start worked. It loaded 9,302 version ranges and 644 checked matches; 288 of those are findings (138 affected, 148 possibly affected, 2 unknown). Every finding shows its evidence (reason, source, data date).
- **App:** reports "ready" on 127.0.0.1:8002.
- **Repo:** private, with no API key, `.env` or database file in Git.

Next: `docs/STAGE4_GUIDE.md`.

## What you can say in interviews after Stage 3

- "I built cached, rate-limit-aware adapters for NVD, OSV, EPSS and KEV, tested with recorded responses."
- "I wrote a version-range matcher with four honest labels, verified on 30+ known cases, including Log4Shell."
- "I handled Linux backports by labelling them 'possibly affected' instead of giving false alarms or false comfort."
