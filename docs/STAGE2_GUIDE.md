# Stage 2 guide: inventory and data import

**Goal:** a real customer can enter **their own** systems and software easily, without editing code or JSON files.
**Time:** about 2–3 weeks at 20 hours a week.
**Starts after:** Gate G1, passed on 25 Nov 2026.

## Why this stage matters

Today CRQ only knows the 11 example assets of "Evergreen Infotech", typed into `assets.json`.
A real customer (say, a small CA firm in Ahmedabad) has their own laptops, website, Tally server and so on.
Stage 2 gives them a way to tell CRQ **what they own**:

1. upload a spreadsheet (CSV),
2. or add things one by one in the browser,
3. or answer simple questions if they don't know version numbers.

> **Analogy:** before a doctor can tell you your health risk, they need your medical history.
> The **inventory** is the customer's "medical history": which systems they have and what runs on them.

## How we work in this stage

Same as Stage 1:

| Who | Does what |
|---|---|
| **Claude (builder)** | Explains each step in plain words, builds one task at a time, runs the checks, writes evidence. |
| **You (owner)** | Read "What and why", run **Your check**, answer **Understand it**. Ask anything unclear. |

**One task = one branch → one PR → check → merge → next task.** (See the PR flow table in `STAGE1_GUIDE.md`.)
After each task you get a short report: what the task is, what was done, and which tools were used.

## Golden rules for this stage

1. **Never trust uploaded files.** Every CSV row is checked. Problems are reported clearly by row number, never silently skipped or guessed.
2. **Money in ₹, as a range.** Loss estimates are stored as **low / likely / high ₹**, because nobody knows an exact number. (The old `business_impact_usd` single number is replaced.)
3. **Old data keeps working.** A migration moves the 11 Evergreen assets into the new tables. Nothing is lost; tested on a **copy** of `evergreen.db`.
4. **Honest labels.** Data a customer guesses is marked **"self-reported"**, so later stages know it is less certain.
5. **Same rules as before:** port 8002 only, no `.db`/`.env`/secrets in Git, repo stays private.

## Progress

| Task | What | Who | Status |
|---|---|---|---|
| S2-T1 | New inventory tables (migration) | Claude builds · you check | ✅ |
| S2-T2 | CSV import with template and clear errors | Claude builds · you check | ✅ |
| S2-T3 | Inventory screens (add / edit / delete) | Claude builds · you check | ✅ |
| S2-T4 | Guided questionnaire ("self-reported") | Claude builds · you check | ✅ |
| S2-T5 | Data-quality panel (coverage %) | Claude builds · you check | ✅ |

## New words in this stage

| Word | Meaning |
|---|---|
| **Inventory** | The list of a customer's systems (assets) and the software on each one |
| **Asset** | One thing worth protecting: a server, website, laptop group, database |
| **Software + version** | e.g. "Apache Tomcat 9.0.80". The version decides which CVEs apply (matching comes in Stage 3) |
| **CSV** | A simple spreadsheet file (comma-separated values). Excel and Google Sheets can save one |
| **Validation** | Checking each input against rules before saving it |
| **Many-to-many table** | `asset_software`: one asset has many programs; one program sits on many assets |
| **Coverage %** | How much of the inventory is complete enough to calculate risk |

---

## S2-T1 · New inventory tables

**What and why.** Today software is stored as a JSON text blob inside each asset, and loss is one USD number.
That can't express "the same Tomcat version runs on 3 servers" or "loss is ₹2L to ₹20L, most likely ₹5L".
We add proper tables through an **Alembic migration** (revision 0004):

| Table | Holds |
|---|---|
| `assets` (extended) | name, type, internet-facing, owner, **loss low / likely / high ₹**, source (`imported` / `manual` / `self-reported`) |
| `software` | vendor, product, version (each combination stored once) |
| `asset_software` | which software is on which asset |

The migration also **copies** the existing 11 Evergreen assets and their software lists into the new tables.

**Decision for you in this task:** today's loss is one US-dollar number (`business_impact_usd`). The migration must turn it into a ₹ range, so we need (1) the exchange rate to use, written down with its date, and (2) the rule for low / likely / high. Claude will suggest using the same multipliers today's maths already uses (0.25× / 1× / 2.5×), so results don't jump.

**Your check**
```sh
.venv/bin/python -m pytest -v -k "inventory or migration"   # all pass
```

**Understand it**
- Why store software in its own table instead of as text inside the asset?
- Why a range (low / likely / high) instead of one number?

**Evidence:** `docs/evidence/S2/S2-T1-tables.md`

---

## S2-T2 · CSV import with a downloadable template

**What and why.** Most customers already keep a spreadsheet of their systems. They download CRQ's **template**, fill it in, and upload it.
Every row is validated. The result is either "100 rows imported" or a clear list like:

```
ERROR   row 12: loss_low (5,00,000) is bigger than loss_high (2,00,000)
ERROR   row 15: duplicate of row 3
WARNING row 7: version is missing (imported; its CVE matches will show as "unknown")
```

**Errors vs warnings:** an **error** means the row is wrong (impossible numbers, duplicates, missing name). A **warning** means the row is incomplete but usable. A missing version is a warning, not an error, because many customers don't know versions (that's why S2-T4 and the coverage panel in S2-T5 exist).

**Safety limits:** maximum file size and row count, only `.csv`. Cells are stored as plain text; cells starting with `=`, `+`, `-` or `@` are made harmless when CRQ exports them again (S7-T6), so Excel can never run them as formulas.
**All or nothing:** if any row has an **error**, nothing is saved, so the inventory is never half-imported. Warnings don't block the import.

**Your check**
```sh
.venv/bin/python -m pytest -v -k csv   # good, empty, malformed and duplicate files all behave as expected
```
Then try it yourself in the browser: download the template, add 3 rows, upload.

**Understand it**
- Why reject the whole file instead of saving the good rows?
- Why is a missing version a warning and not an error?
- What could go wrong if CRQ trusted uploaded text without checking it?

**Evidence:** `docs/evidence/S2/S2-T2-csv-import.md`

---

## S2-T3 · Inventory screens

**What and why.** A new page in the dashboard to **add, edit and delete** assets and their software, for people who prefer clicking to spreadsheets. Same validation rules as the CSV import (shared code, so both always agree).

**Your check**
```sh
.venv/bin/python -m pytest -v -k browser   # a headless browser adds an asset end to end
```
This adds **Playwright** (a free tool that drives a hidden browser) to `requirements-dev.txt`. It downloads a browser of about 150 MB once.
Then open http://127.0.0.1:8002, add one asset, edit it, delete it.

**Understand it**
- Why should the CSV import and the screen use the **same** validation code?

**Evidence:** `docs/evidence/S2/S2-T3-screens.md` (with screenshots)

---

## S2-T4 · Guided questionnaire

**What and why.** Many small businesses don't know what "Apache Tomcat 9.0.80" means. The questionnaire asks simple questions:

> Do you use Tally? Which version? · Is your website on WordPress? · Do staff use Windows 10 or 11?

Each answer creates inventory rows marked **"self-reported"**, so later stages treat them as less certain.

**Your check**
```sh
.venv/bin/python -m pytest -v -k questionnaire
```

**Understand it**
- Why label these rows "self-reported" instead of treating them like imported data?

**Evidence:** `docs/evidence/S2/S2-T4-questionnaire.md`

---

## S2-T5 · Data-quality panel

**What and why.** A panel that shows how complete the inventory is, for example:

> Coverage 78% · 4 software items without a version · 2 assets without a loss estimate · 3 self-reported

This tells the customer **what to fill in next** and stops CRQ from looking more certain than it is.

**Your check**
```sh
.venv/bin/python -m pytest -v -k quality   # panel numbers match the test fixtures
```

**Understand it**
- Why is showing "78% complete" more honest than showing only the risk number?

**Evidence:** `docs/evidence/S2/S2-T5-quality.md`

---

## Gate G2: Stage 2 is complete when ALL are true

```sh
cd ~/Desktop/PROJECT/CRQ
.venv/bin/python -m pytest -v        # all pass
git status                           # clean
```

- [x] A new user can import **100 assets from CSV in under 5 minutes**, with clear errors and warnings by row
- [x] The 11 Evergreen assets survived the migration (tested on a copy of `evergreen.db`)
- [x] Assets can be added, edited and deleted in the browser
- [x] The questionnaire creates "self-reported" rows
- [x] The data-quality panel shows correct numbers
- [x] The app still starts with `.venv/bin/python run.py` on 127.0.0.1:8002
- [x] Everything is merged through PRs and pushed (private repo)

**✅ Gate G2 passed on 26 Nov 2026:** 115 tests pass, migration 0004 checked on a fresh copy of the real `evergreen.db` (11 assets, 12 software rows, app "ready", coverage 100%). The new code was started on a private socket, because the live 8002 dashboard was still running the old code. Naman restarts 8002 with `.venv/bin/python run.py` (backup in `backups/2026-11-26-before-0004/`). Next: `docs/STAGE3_GUIDE.md`.

When all are ticked, say **"Stage 2 done, please verify"**. Claude re-runs every check, updates `docs/STAGE3_GUIDE.md` with anything learned, and Stage 3 starts.

## What you can say in interviews after Stage 2

- "I designed a normalised inventory schema (assets, software, a many-to-many link) and migrated legacy JSON data without loss."
- "I built a validated CSV import with all-or-nothing saving and row-level error messages."
- "I made data quality visible: the product shows coverage and self-reported data instead of hiding uncertainty."
