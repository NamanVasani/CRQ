# R1-B: a real first run, and numbers you can believe

**Date:** 4 December 2026 · **Fixes audit items:** B1 (demo company on a new install), B3 (range contradicts the
average), B4 (turnover band distorts the level), B5 (other risks the same for every business), C3 (version asked for
unknown products), C4 (one loss size for every system), M6 (headcount, sector, records at onboarding).

## What changed, in plain words

1. **A new install starts empty.** The made-up "Evergreen Infotech Solutions" company is only loaded when
   `DATA_MODE=demo` or `CRQ_SEED_DEMO=on`. On an empty real install the first organisation is called "My business"
   until the owner names it. An existing database is never changed (nothing deleted, nothing added, the live
   database keeps its organisation 1 as it is).
2. **Sign-up asks about the business:** name, kind of business, number of people and the yearly turnover as a ₹ number
   (optional, with "prefer not to say"). Settings can change all of them; My Business also asks how many customer or
   patient records are kept. Stored as settings (no database migration). Old turnover bands keep working: the band's
   middle is used only when no number was given. The Getting started list is no longer pre-ticked (there is nothing in
   the list until the owner adds it).
3. **Dashboard numbers agree.** The headline is the expected (average) loss. Under it: "Most years: ₹X to ₹Y, average ≈
   ₹Z". When the average is above that range, it says why ("because a rare bad year costs much more"). The level uses
   the exact turnover.
4. **Other risks fit the business:** scaled by people, sector, turnover, records kept and what was entered (AnyDesk /
   TeamViewer / RDP, NAS box, Windows 10 or older, WhatsApp Business, online payments). A new **payment fraud** risk
   (fake "bank details changed" email, UPI / QR trick) is counted, since Indian reports show it is the most common
   money loss of small businesses. Every factor is in `app/calibration_sources.json` with its source or the label
   "estimate" (rules: `docs/v2_customer_rules.md` section 2d).
5. **Sizes per system:** the pre-ticked size follows the kind of system and the sector (accounts or patient system
   Large, website and WhatsApp Small, …). No version is asked for unknown or custom-built products.
6. **New questions** in My Business: clinic / hospital software, WhatsApp Business, firewall / VPN, NAS box (with the
   2026 I4C warning to CA firms), plus records kept. Remote access (AnyDesk / TeamViewer / RDP) was already asked.

## The two audit personas, before and after

Fresh temporary databases (never the live app), no internet (so no known weaknesses were found: software risk uses the
default rate), the same answers as in the audit. "Before" = `main` at 95d4430, where the owner first had to delete the
11 demo systems and could only pick a turnover band. Script: `scratchpad/r1b_tools/personas.py`.

| | A: CA office, 6 people, ₹2 crore | | B: clinic, 25 people, ₹8 crore | |
|---|---|---|---|---|
| | before | after | before | after |
| Company shown after sign-up | Evergreen Infotech Solutions (11 demo systems) | Sharma & Associates (0 systems) | Evergreen Infotech Solutions (11 demo systems) | CityCare Clinic (0 systems) |
| Turnover used | ₹3 crore (band middle) | ₹2 crore (own figure) | ₹20 crore (band middle) | ₹8 crore (own figure) |
| Other risks a year, before any system is entered | ₹4.8 lakh | ₹4.2 lakh | ₹4.8 lakh (same as A) | ₹15.2 lakh (₹17.3 lakh with records) |
| Expected loss a year, after the questions | ₹5.3 lakh | ₹5.6 lakh | ₹9.0 lakh | ₹20.5 lakh |
| Share of turnover / level | 1.8% Medium | 2.8% Medium | 0.45% **Low** | 2.6% Medium |
| "Most years" line | "nothing to ₹6.5 lakh" | "₹0 to ₹6.7 lakh, average ≈ ₹5.6 lakh" | "nothing to ₹6.9 lakh" | "₹4.7 lakh to ₹24 lakh, average ≈ ₹20.5 lakh" |
| Bad year (1 in 20) | ₹18.5 lakh | ₹23.6 lakh | ₹55.1 lakh | ₹78.1 lakh |
| Loss sizes of the systems | all ₹6 lakh | ₹1 lakh (website) to ₹10 lakh (Tally, e-mail) | all ₹40 lakh | ₹4 lakh (WhatsApp) to ₹40 lakh (patient system, staff PCs) |
| Payment fraud | not counted | ₹0.7 lakh | not counted | ₹2.9 lakh |

What moves the numbers now: A's other risks rise from ₹4.2 lakh to ₹5.1 lakh once AnyDesk and Windows 10 are entered
(ransomware ₹1.9 lakh, the biggest single risk); the total goes up 35%. B's are higher than A's because of 4× the
people, 4× the turnover, patient data and the clinic sector. Both stay **Medium**, which matches the audit's own reading
(A "plausible but high", B "understated by the band").

## Tests

- `tests/test_r1b.py` (20 tests, incl. 4 Hypothesis rules: the "most years" words always show the average and never
  contradict it; the scale only grows with more people or more turnover and stays within its limits; scaled scenarios
  never pass the turnover cap; nothing known = the starter defaults).
- `tests/test_r1b_browser.py` (Playwright): sign-up with the business questions on an empty install → own name on the
  Dashboard, 0 systems, Getting started "0 of 5", exact turnover used, Settings shows the answers; the clinic wizard
  pre-ticks Large for custom clinic software, shows the I4C NAS warning and asks no version for it.
- Updated older tests for 6 scenarios (payment fraud), phishing λ 0.5, the new wizard first step and Settings fields.
- Full suite: see the PR (0 failed, 0 skipped); ruff clean.

## Open questions for Naman

1. The factors (people, sector, exposures, records) are rules of thumb labelled "estimate"; please sanity-check the
   sector table and whether B's ₹20 lakh / year feels right for a 25-person clinic.
2. Should the wizard hide the clinic question for non-clinic sectors (it is shown to everyone with "No" pre-ticked)?
3. A second business still cannot sign up on the same install unless `CRQ_SIGNUP=open` (audit B9, not in this task).
