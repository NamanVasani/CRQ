# RISK-T5: calibrated loss figures with sources

**Date:** 4 December 2026 · **Branch:** `risk-t5-calibrated-losses` · **Maths changed:** default inputs only (no
engine change) · **Stored customer data changed:** no · **Migration:** none · **Live database:** only read (SQLite
backup API into scratch copies)

## What the task was (plain words)

CRQ's loss sizes, how often each risk happens, the Low / Medium / High lines and the task costs were "rules of
thumb". This task checked them against real public reports (Cyentia IRIS 2025, Verizon DBIR 2025, IBM 2025 India,
Sophos 2025 India, CERT-In), changed the ones the data supports, and labelled every number honestly as
**sourced**, **adjusted** (worked out from a report by a written step) or **estimate** (no report fits).

## What was done

| Part | Where |
|---|---|
| All calibrated numbers + the reports (name, year, page, URL, fit for Indian SMEs) + review-by date | `app/calibration_sources.json` |
| Small loader (`value`, `based_on`, `public`) | `app/calibration.py` |
| Wizard sizes, risk levels, caps, scenarios, task costs now read the file | `app/customer/business.py`, `profile.py`, `actions.py`, `app/risk/scenarios.py` |
| `GET /api/v2/calibration` (sources, every constant with its basis, "based_on" line) | `app/api/calibration.py`, `app/main.py` |
| "Based on: Cyentia IRIS 2025, adjusted for Indian SMEs." added to the wizard's size rule; scenario "Defaults:" line names the reports (no change in `app/web`) | `business.py`, `scenarios.py` |
| Derivations, verified figures table, what stays an estimate, yearly review steps | `docs/calibration.md`, `docs/v2_customer_rules.md` |

### Changed values

| Value | Before | After | Why |
|---|---|---|---|
| Sizes without turnover | ₹1 lakh / ₹5 lakh / ₹25 lakh | ₹1.5 lakh / ₹6 lakh / ₹15 lakh | 0.5% / 2% / 5% of a typical ₹3 crore turnover, so they agree with the turnover rule (old saved sizes still recognised) |
| Risk level without turnover | ₹5 lakh / ₹25 lakh | ₹3 lakh / ₹10 lakh | 1% and 3% of ₹3 crore; the old lines did not match the rule they claimed |
| Ransomware chance a year | λ 0.1 (9.5%) | λ 0.06 (5.8%) | IRIS 9.3% × 0.6-0.67 (small firms) × DBIR 88% ransomware share |
| Ransomware high cost | ₹50 lakh | ₹1 crore | DBIR median ransom paid $115,000 ≈ ₹1 crore |
| Misconfiguration chance | λ 0.2 | λ 0.1 | DBIR: mistakes are 1% of SMB breaches (18% in large firms) |

Kept, now with a label: turnover shares 0.5% / 2% / 5% (Small backed by IRIS median 0.65% of revenue), 1% / 3% levels,
caps, phishing (likely ₹2 lakh = IRIS 0.65% × ₹3 crore), stolen password, supplier breach, task costs.

## Before and after

Expected loss a year (10,000 simulated years). "Before" = code on `main`, "after" = this branch, same database copy.

| Case | Before | After | Level |
|---|---|---|---|
| Org 1, copy of `evergreen.db` as it is (no band) | ₹53.08 crore (software ₹53.03 cr + other ₹5.09 lakh) | ₹53.08 crore (other ₹4.79 lakh) | High → High |
| Org 1, copy after the RISK-T3 demo-loss reset (band ₹5-50 crore) | ₹8.19 crore (40.95% of ₹20 crore) | ₹8.19 crore (other ₹4.79 lakh) | High → High |
| Sample new SME via the wizard, no band (WordPress, TallyPrime, Gmail, Windows 10, Razorpay) | ₹5.87 lakh | ₹5.44 lakh | Medium → Medium (now judged against ₹3 / ₹10 lakh) |
| Same SME, band ₹1.5-5 crore | ₹5.79 lakh (1.93%) | ₹5.45 lakh (1.82%) | Medium → Medium |

Plain reading: for org 1 the software weaknesses (unpatched, actively exploited) dwarf everything, so calibration
moves only the "other risks" line (₹5.09 lakh → ₹4.79 lakh, mostly the lower ransomware chance). For a small
business with few known weaknesses, phishing and stolen passwords dominate; the new no-turnover sizes are bigger
for Small / Medium and smaller for Large. The no-turnover level lines are stricter (₹10 lakh is now High), which
matches the 1% / 3% of turnover rule.

## What stays estimate-only

Phishing frequency and high cost, stolen password and supplier breach (frequency and cost), misconfiguration cost,
Medium / Large shares, all level lines, both caps, all task costs, ₹88 per US$, ₹3 crore typical turnover. Not
verified and not used: IBM per-record cost for India, Sophos India median payment (reported two ways), CERT-In 2024
count. There is no lost-laptop scenario in CRQ.

## Tests

`tests/test_risk_t5.py` (10 tests): every constant has a basis and a reason; adjusted / sourced values name a known
report; every report has URL, year, page and an "applies to Indian SMEs" note; every value the code reads is in the
file and every file value is used; presets = share × typical turnover; levels, caps, scenarios and task costs equal
the file; the ransomware derivation recomputed; review date about a year away; old sizes still recognised; API and
"Based on" lines. Updated expectations in `test_controls.py`, `test_customer_v2.py`, `test_risk_t2.py`,
`test_scenarios.py`, `test_structure.py`.

## Tools used (explained simply)

- **Web search + the reports' own PDFs**: found the 2025 figures and checked page numbers in the original files.
- **JSON file**: a plain text list of numbers and sources that both people and the program can read.
- **pytest / ruff / GitHub Actions**: run all tests, check code style, and repeat both on GitHub.
- **SQLite backup API**: copied the live database read-only, so before/after numbers never touched it.
