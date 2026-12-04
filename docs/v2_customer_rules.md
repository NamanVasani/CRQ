# Customer UI v2: the rules behind the plain answers

The customer screens (Dashboard, My Business, Action Plan, Security Habits, Alerts, Reports & Compliance,
Settings) show **answers, not maths**. They use the same engines as the expert screens; this page lists every
rule of thumb they add, so anyone can check or change them. All are CRQ rules of thumb for Indian small and
medium businesses (SMEs), **not measured figures**. Since RISK-T5 (4 December 2026) every number is read from
`app/calibration_sources.json`, labelled *sourced*, *adjusted* or *estimate*, with the public report behind it:
see `docs/calibration.md`.

## 1. Risk level: Low / Medium / High (`app/customer/profile.py`)

Expected loss this year = software-weakness risk (sum of every asset's expected loss) + the other risks
(phishing, ransomware, stolen password, …), the same two totals the expert view shows.

| Turnover known? | Low | Medium | High |
|---|---|---|---|
| Yes (band chosen in My Business) | below 1% of turnover | 1% to below 3% | 3% or more |
| No | below ₹3 lakh a year | ₹3 lakh to below ₹10 lakh | ₹10 lakh or more |

Why: about 1% of turnover can usually be absorbed from normal profit; 3% or more wipes out a large part of a
year's profit for a typical SME (net margins of roughly 3-10%). Without a turnover, a typical small business of
₹1-5 crore turnover is assumed: 1% and 3% of about ₹3 crore = ₹3 lakh and ₹9 lakh, rounded to ₹3 lakh and
₹10 lakh (RISK-T5; before, ₹5 lakh and ₹25 lakh, which did not match the 1% / 3% rule). Each band counts as one turnover: under ₹40 lakh = ₹25 lakh,
₹40 lakh-₹1.5 crore = ₹1 crore, ₹1.5-5 crore = ₹3 crore, ₹5-50 crore = ₹20 crore, over ₹50 crore = ₹75 crore.
The screen always shows which rule was used.

## 2. "If this stopped or leaked, what would it cost you?" (`app/customer/business.py`)

| Answer | Likely cost | Range used by the model (low - high) |
|---|---|---|
| Small | ₹1.5 lakh | ₹37,500 - ₹4.5 lakh |
| Medium | ₹6 lakh | ₹1.5 lakh - ₹18 lakh |
| Large | ₹15 lakh | ₹3.75 lakh - ₹45 lakh |
| My own amount X | X | X/4 - 3X |
| Not sure | no estimate yet | (the data-quality list asks again later) |

RISK-T5: the fixed sizes are the turnover shares below applied to a typical ₹3 crore business (before: ₹1 lakh,
₹5 lakh, ₹25 lakh; amounts saved with those are kept and still shown as Small / Medium / Large).

**When the turnover band is known (RISK-T2, 4 December 2026)** the sizes follow the business instead of fixed ₹:

| Answer | Likely cost | Range (low - high) | Example: ₹5-50 crore band (counted as ₹20 crore) |
|---|---|---|---|
| Small | 0.5% of turnover | ¼× - 3× | ₹10 lakh (₹2.5 lakh - ₹30 lakh) |
| Medium | 2% of turnover | ¼× - 3× | ₹40 lakh (₹10 lakh - ₹1.2 crore) |
| Large | 5% of turnover | ¼× - 3× | ₹1 crore (₹25 lakh - ₹3 crore) |

Why: 0.5% ≈ a few days of a typical SME's sales (and close to the median incident in Cyentia IRIS 2025: 0.65% of
revenue); 2% ≈ about a week of sales plus recovery costs; 5% ≈ a
serious incident (weeks of downtime, legal and customer costs). Large × 3 is 15% of turnover, still well below
the cap. The wizard asks the turnover first, and the size words change with the answer. Only new answers use
these sizes: amounts already saved are never rewritten.

### Turnover cap and the "please check" flag (RISK-T2)

| Turnover known? | What CRQ does with an asset's loss range |
|---|---|
| Yes | While calculating, **one incident on one asset costs at most 50% of the band's turnover** (e.g. ₹10 crore for the ₹5-50 crore band, ₹1.5 crore for ₹1.5-5 crore, ₹12.5 lakh under ₹40 lakh). Every simulated incident (main loss + follow-on costs) is cut at that amount. The asset shows *"Capped at X based on your turnover … Your own figure is kept unchanged"*. |
| No | No cap. An asset whose **high** loss is above **₹10 crore** shows *"This looks very large — please check"*, asking the owner to correct it or add the turnover. |

Why 50%: an incident that costs more than half a year's turnover would close most SMEs; above that, the
figure is no longer a cost the business would pay but the end of the business, so counting more says nothing
useful. Why ₹10 crore without a turnover: it is far above any preset (Large high = ₹75 lakh) and above what
a typical ₹1-5 crore business could lose, so it is most likely a typing or conversion mistake (as the
migrated US$ ranges were, see RISK-T1). The typed amounts stay in the database; the cap is applied only at
calculation time (the Dashboard, the expert view, saved checks and the budget planner all use it).

The Dashboard risk level (section 1) is unchanged: % of turnover when known, ₹ bands otherwise.

Small ≈ a few days of lost sales or a small clean-up; Medium ≈ weeks of disruption, paid recovery work and unhappy
customers; Large ≈ a serious data leak or ransomware with long downtime, legal and customer costs. The range is
wide on the high side on purpose: cyber losses are skewed (most incidents are small, a few are very big).

The wizard never guesses a software version (same rule as since S2-T6): a product is saved with "version
unknown" unless the answer names one (e.g. Windows 11), and unknown is never treated as safe.

## 2b. How often a break-in happens (λ rule v2, `app/risk/lambda_rule.py`, RISK-T2)

Each asset is broken into **at most once a year**, with chance **1 − e^(−λ)**; a product's many weaknesses
count once (see `docs/lambda_rule.md`). Before, λ = 4.3 meant 4 or 5 full losses of the same system every year.

## 2c. Company-wide cap and scenarios (RISK-T3)

| Turnover known? | What CRQ does with the whole company's yearly loss |
|---|---|
| Yes | Each simulated year, all losses together (every asset + phishing, ransomware, stolen password, misconfiguration, supplier breach) count as **at most 100% of the band's turnover** (e.g. ₹20 crore for ₹5-50 crore). When this trims any years the Dashboard says so in plain words. |
| No | No cap. The please-check flags stay, and the Dashboard asks the owner to add the turnover. |

Why 100%: a business cannot lose more than a whole year's turnover in one year; beyond that it has closed, and a
bigger number says nothing useful. The **expected loss** is the average of 10,000 simulated years, so it normally
stays well below the cap: the cap only trims the worst years. (If the expected loss itself is near the cap, nearly
every year is a catastrophe, and the inputs need checking.)

Scenarios now follow the asset rule: each kind happens **at most once a year**, chance 1 − e^(−λ)
(phishing λ 0.6 → 45%), and one incident is cut at the 50% per-incident cap when the band is known.
RISK-T5: ransomware λ 0.1 → 0.06 (≈ 6% a year) and high cost ₹50 lakh → ₹1 crore; misconfiguration λ 0.2 → 0.1
(see `docs/calibration.md` for the derivations).

Dashboard ₹ lines: **expected loss** (average year), **most years** = P25 to P75 of the simulated company totals
(half of the years land in this range), and **a bad year (1 in 20)** = P95.

The sample company can be given realistic sizes with the opt-in script `scripts/reset_demo_losses.py` (dry run by
default; `--apply` writes a backup copy first; critical → Large, high → Medium, others → Small; band ₹5-50 crore).

## 2d. Your business, not a typical one (R1-B)

**Sign-up asks** (all optional except the business name): kind of business (CA / accounting, clinic / hospital,
manufacturing, retail / trading, IT services, school, other), number of people, and the yearly turnover as a ₹ number
("prefer not to say" is allowed). Settings and My Business can change them later; My Business also asks how many
customer or patient records are kept. Stored in `risk_settings` as `profile:turnover_inr`, `profile:sector`,
`profile:employees`, `profile:records_band` (no new table, no migration).

**Turnover used:** the exact ₹ figure when given; otherwise the old band's middle (older profiles keep working, nothing in
the database is rewritten); otherwise none (typical-business ₹ thresholds). The level, the caps and the Small / Medium /
Large sizes all use this one figure. Example: the audit's ₹8 crore clinic was counted as ₹20 crore (band middle) and
shown "Low"; with its real turnover it is compared with ₹8 crore.

**Other risks (phishing, ransomware, stolen password, misconfiguration, supplier breach, payment fraud)** start from the
labelled defaults for a ~10-person, ₹3 crore business and are scaled (every factor in `app/calibration_sources.json`):

| What | Changes | Rule |
|---|---|---|
| People | how often | × (people / 10) ^ k, k = 0.5 for scenarios that need one person to be fooled (phishing, payment fraud, stolen password), 0.3 / 0.2 for the others; kept within 0.4×–3× |
| Sector | how often and cost | e.g. clinic: ransomware × 1.3 / × 1.3; CA: ransomware × 1.2 and payment fraud × 1.3; retail: payment fraud × 1.5 |
| What you entered | how often | remote-access tool (AnyDesk / TeamViewer / RDP) ransomware × 1.4, stolen password × 1.3; NAS box ransomware × 1.3; Windows 10 or older ransomware × 1.2; WhatsApp Business / online payments: payment fraud × 1.2 |
| All "how often" together | | kept within 0.3×–5× of the default |
| Turnover | cost | × (turnover / ₹3 crore) ^ 0.5, kept within 0.25×–6×; the 50% per-incident and 100% per-year caps still apply |
| Records kept | cost of data incidents | under 1,000 × 0.8 · 1,000–10,000 × 1 · 10,000–1 lakh × 1.2 · over 1 lakh × 1.4 |

The scale is saved with each check (`scenario_scale` in its inputs), so an old check replays exactly; an owner's own
scenario value is never scaled. **Payment fraud** (a fake "bank details changed" email, a lookalike supplier address or
a UPI / QR trick) is new: λ 0.15 (estimate), cost ₹50,000 / ₹4 lakh / ₹20 lakh, the high end being the ≈ ₹19.5 lakh median
of public Indian small-business BEC / UPI cases (adjusted: only big cases reach the news). Phishing's λ went from 0.6 to
0.5 because money tricks are now counted there.

**Sizes per system:** the size pre-ticked in My Business follows the kind of system and the sector
(`size_default.*`): accounts software, patient system, database and NAS Large; a website and WhatsApp Small; the rest
Medium; a clinic's staff computers and a CA's files and e-mail Large. The owner can change any of them. No version is
asked for an unknown product ("… (product unknown)") or custom-built software.

**Dashboard:** the headline is the expected (average) loss. Under it: "Most years: ₹X to ₹Y, average ≈ ₹Z" (the middle
half of simulated years). When the average is above that range (a rare very costly year pulls it up), the words say so
("… because a rare bad year costs much more") instead of showing a range that seems to leave the average out.

## 3. Action Plan tasks: typical cost and time (`app/customer/actions.py`)

| Task | One-time cost | Work |
|---|---|---|
| Update a program with known weaknesses | ₹5,000 (an IT person's time) | about 2 hours |
| Turn on 2-step login (MFA) | ₹0 (free in Gmail / Microsoft 365) | about 1 day |
| Switch on automatic security updates | ₹0 | about 2 hours |
| Offline backup + test restore | ₹15,000 (drive + time) | about 1 day |
| Staff security / fake-email training | ₹10,000 | about half a day |
| Modern antivirus (EDR) everywhere | ₹40,000 (≈ ₹2,000 a device, 20 devices) | about 2 days |

"₹ saved a year" is the budget planner's saving of that task alone (same random years before and after).
"Quickest fix" = the task with the least work that still saves money.
