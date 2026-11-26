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
| S2-T6 | Software table with catalogue (S2-T3 v2, added after Gate G2) | Claude builds · you check | ✅ |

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

## S2-T6 · Software table with catalogue (S2-T3 v2)

**Why this task was added.** S2-T3 shows software as small text lines under each asset, and the owner must type vendor, product and version from memory. Owners think in terms of "the programs we use", so this task gives software its own table, with help to fill it in. It was added on 26 Nov 2026, after Gate G2. G2 stays passed; S2-T6 must be done before Stage 3 starts.

### What the customer sees

| Asset (installed on) | Vendor | Software | Version | Data source | Actions |
|---|---|---|---|---|---|
| Accounts PC | Tally Solutions | TallyPrime | 4.1 | manual | Edit · Delete |
| Accounts PC | Microsoft | Windows | **I don't know** | self-reported | Edit · Delete |
| Office website | WordPress | WordPress | 6.4.2 | imported | Edit · Delete |

- **Rows:** one row per software item on one asset, so the table reads top to bottom. The "Asset" column is needed because the same program can sit on several assets.
- **Filters:** a search box and an asset filter keep the table usable with 100+ rows.
- **Adding:** "+ Add software" adds a new empty row in place, and **"+ Add another"** keeps adding rows. "Save all" saves them together, all or nothing, like the CSV import.
- **Software box:** type "tal" and see "TallyPrime (Tally Solutions)" and "Tally.ERP 9 (Tally Solutions)". Picking one fills in the vendor.
- **Version box:** after a product is picked, it shows that product's known versions as **suggestions** (e.g. TallyPrime: 5.1, 5.0, 4.1, 4.0 …), plus "Other (type it)" and "**I don't know my version**".
- **Starting empty:** the version box is **always empty at the start**. The customer must pick a version, type one, or choose "I don't know". Nothing is pre-selected.
- **Products not in the list:** "Use '<what I typed>' (not in the list)" lets the owner type any vendor, name or version. The row is saved and marked *not in catalogue*.
- **Editing and deleting:** Edit opens the row in place. Delete asks first, and removes the software from **that asset only**.

### Rules

1. **Never assume a version.**
   - CRQ never fills in, guesses or "upgrades" a version.
   - Suggestions are only suggestions.
   - "I don't know" is saved as *unknown* (no version). It shows as a warning, never as an error.
   - This also fixes the questionnaire, which saves version `6.6` for "Tally.ERP 9" although the owner never said that. From now on the questionnaire saves the version only when the owner chose one.
2. **One rulebook:** rows are checked by the same `validate_software` as the CSV and the asset form. The same duplicate rule applies: the same vendor + product + version twice on one asset is an error.
3. **Shared software is never edited in place.** A `software` row is shared by every asset that runs it (S2-T1). "Edit" on one asset **moves that asset's link** to the right software row, creating that row if it's new. Other assets are untouched.
4. **Data source per row:** a source on each link (`imported` / `manual` / `self-reported`), because one asset can mix rows from the CSV, the questionnaire and this screen.
5. **Gaps are visible:** the S2-T5 panel counts:
   - "version unknown" (owner chose "I don't know"),
   - "version missing" (left blank in a CSV),
   - "not in catalogue" (typed by hand),
   - and the to-do list names each row.
6. **Simple words:** no "CPE", "vendor string" or "semver" on screen. Labels are "Company", "Program" and "Version".
7. **No CVE matching here.** The catalogue only helps people type names correctly. Matching names and versions to CVEs stays in Stage 3 (S3-T4, S3-T5).

### Backend changes this needs (found in the review)

| # | Change | Why |
|---|---|---|
| B1 | **Migration 0005:** add to `asset_software`: `source`, plus `version_status` (`known` / `owner_unknown` / `missing`) and `in_catalogue` (yes/no) | Today the source lives only on the asset, and a blank version can't be told apart from "the owner said they don't know" |
| B2 | Software-row API: `GET /api/inventory/software` (one row per link, with search and asset filter), `POST` (many rows, all or nothing), `PUT /…/{asset_id}/{software_id}` (re-link), `DELETE /…/{asset_id}/{software_id}` | The current API works per asset only |
| B3 | Catalogue API: `GET /api/inventory/catalogue?q=tal` (up to 10 matches) and `GET /api/inventory/catalogue/{id}/versions` | For the autocomplete and version suggestions |
| B4 | Questionnaire: drop the assumed `6.6` (Tally.ERP 9 has no version unless the owner says). Cloud services keep the marker `cloud` with `version_status = known`; the provider patches them | Rule 1 |
| B5 | Quality panel: the three counts in rule 5 | Rule 5 |
| B6 | Browser test (Playwright) for the whole flow, plus API tests | Your check |

### The catalogue (a dependency): decision for you

The catalogue is a list of products and their versions. It is **not** a list of CVEs. Options, all ₹0:

| Option | What | Good | Bad |
|---|---|---|---|
| **A. Small local list (suggested)** | `app/inventory/catalogue.json`, about 80–120 products common in Indian small businesses (Tally, Busy, Marg, Windows, Office, WordPress, AnyDesk, Quick Heal …), each with vendor, aliases and a short version list. Kept in Git, with a date and a source note per product | Works offline, fast, easy to check, no outside service | Must be updated by hand (a few minutes a month) |
| B. endoflife.date | Free public API with release versions for about 400 products | Versions stay fresh | Internet needed, mostly IT products (little Indian business software) |
| C. NVD CPE dictionary | NVD's official product names (over 1 million) | Directly usable for CVE matching | Huge and technical, and it is Stage 3 work (S3-T5) |

Suggestion: **A now**. Previously entered software in the customer's own inventory also appears in the suggestions. Option B can refresh the version lists later. Option C belongs to Stage 3, which will link catalogue entries to CPE names through the alias list (S3-T5).

**Your check (when built)**
```sh
.venv/bin/python -m pytest -v -k "software_table or catalogue"
.venv/bin/python -m pytest -v -k browser
```
Then in the browser, at http://127.0.0.1:8002:
1. Add TallyPrime from the list.
2. Add a program that isn't listed.
3. Add a row with "I don't know my version".
4. Edit one row and delete one.
5. Watch the quality panel count the unknown version.

**Understand it**
- Why is a pre-filled "latest version" dangerous in a risk tool?
- Why does editing one asset's software create or re-link a row instead of changing the shared one?

**Evidence:** `docs/evidence/S2/S2-T6-software-table.md` (with screenshots)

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
