# How CRQ calculates cyber risk (methodology v2)

**Version:** 2 (after the Stage 1 fixes) · **Written:** 23 November 2026 · **Status:** draft, waiting for Naman's review
**Code it describes:** `app/risk/engine.py` (the maths), `app/services/assessment.py` (company totals), `app/intel/feeds.py` (threat data)

---

## The 5-minute version

1. A company lists its **assets** (servers, apps). For each one it says how important it is, whether it faces the internet, roughly how much money a serious incident would cost, and which known weaknesses (**CVEs**) its software has.
2. CRQ downloads three public facts about each CVE: **EPSS** (how likely attackers are to use it soon), **KEV** (whether it is already being used in real attacks) and **CVSS** (how bad it is if used).
3. From these, CRQ estimates **how many successful attacks per year** to expect on each asset, and **how much each one costs**.
4. Then it **plays out 10,000 possible years** with random chance (a *Monte Carlo simulation*). Some years have no attack, some have one, some have several, and costs vary.
5. From those 10,000 years it reports the **average yearly loss (ALE)**, a **typical year (P50)**, a **bad year (P95: only 1 year in 20 is worse)**, and a **curve** showing the chance of losing more than any amount.
6. For the whole company it **adds up the losses inside each simulated year first**, then reads off the same figures. (Adding the P95s of the assets would be wrong; section 5 shows why.)

CRQ gives **estimates for planning and prioritising, not predictions**.

---

## 1. What CRQ estimates, and what it does not

**It estimates:** how much money a company could lose per year from the *known* weaknesses in the software on the assets it lists, and which assets carry most of that risk.

**It does not:**
- **scan or test** systems, or find new weaknesses (it uses the CVE list it is given);
- **fix** anything;
- **predict** what will happen this year (it describes a range of possible years);
- cover risks other than listed CVEs (phishing, insider mistakes, misconfiguration, and so on come later, in Stage 4);
- replace an insurance actuary or an auditor.

All amounts are in **US dollars** in this demo.

---

## 2. Inputs

### Per asset (from the company)

| Input | Example | Used for |
|---|---|---|
| Criticality tier | critical / high / medium | How often attackers try (section 3, step 2) |
| Internet-facing | yes / no | Exposed assets are tried more often |
| Business impact | $900,000 | The size of a typical serious incident |
| Software and its CVEs | MOVEit Transfer 2023.0.0: CVE-2023-34362 | Which weaknesses apply |

### Per CVE (downloaded, free and public)

| Source | What it says | Range |
|---|---|---|
| **EPSS** (FIRST.org) | Probability that the CVE is exploited in the next **30 days** | 0 to 1 (0% to 100%) |
| **KEV** (CISA, US government) | The CVE is on the list of weaknesses **known to be exploited** in real attacks | yes / no |
| **CVSS** (NVD, US government) | How severe the weakness is if exploited | 0 to 10 |

**How CVSS is read (since S1-T8):** CVSS has versions (2.0, 3.0, 3.1, 4.0). CRQ uses the **newest version available**. If NVD lists several scores for that version, it uses **NVD's own score** (marked "Primary") rather than another organisation's ("Secondary"). If there is no score, CVSS is **unknown**, never 0.

**Freshness (since S1-T9):** for each source CRQ records when it last tried, when it last succeeded and any error. Data older than **48 hours** is shown as *stale*. A failed download never makes old data look new.

---

## 3. Step by step

The steps use the real top-risk demo asset, **Partner File Exchange**, as the example:

> critical tier · internet-facing · business impact **$900,000** · one CVE: **CVE-2023-34362** (MOVEit),
> EPSS **0.999**, in **KEV**, CVSS **9.8** (v3.1)

### Step 1: Clean the CVE list
Each CVE is counted **once**, and the list is sorted. A CVE listed under two software products is one weakness, not two. *(Fixed in S1-T6; before, a duplicate turned a 50% chance into 75%.)*

### Step 2: How often attackers try (Threat Event Frequency, TEF)
Attempts per year, starting from the tier and then multiplied:

| Factor | Value |
|---|---|
| Base by tier | critical **1.2**, high **0.6**, medium **0.2** |
| Internet-facing | × **1.5** |
| Any CVE in KEV | × **2.5** |

Example: 1.2 × 1.5 × 2.5 = **4.5 attempts per year**.

### Step 3: How likely an attempt succeeds (vulnerability)
CRQ combines the EPSS scores of the asset's CVEs as "the chance that **at least one** weakness works":

  vulnerability = 1 − (1 − EPSS₁) × (1 − EPSS₂) × …

The result is kept between **1% and 95%**. Example: EPSS 0.999 is capped to **0.95**.

### Step 4: Successful attacks per year (Loss Event Frequency, LEF)
  LEF = TEF × vulnerability. Example: 4.5 × 0.95 = **4.275** successful attacks in an average year.

### Step 5: How much one attack costs
First the business impact is scaled by severity:

  severity scale = 0.75 + (highest known CVSS ÷ 20)

This gives 0.75 for CVSS 0 and 1.25 for CVSS 10. With no known CVSS, the neutral value 5.0 is used (scale 1.0). Example: 0.75 + 9.8 ÷ 20 = **1.24**, so the impact basis is $900,000 × 1.24 = **$1,116,000**.

The cost of an attack is then drawn from two **PERT distributions**. A PERT distribution turns three numbers (lowest, most likely, highest) into realistic random amounts that cluster near "most likely":

| Part | Lowest | Most likely | Highest | Average |
|---|---|---|---|---|
| Primary loss (response, downtime, recovery) | 0.25 × | 1.0 × | 2.5 × | 1.125 × |
| Secondary loss (customers, fines, reputation) | 0.1 × | 0.4 × | 1.2 × | 0.483 × |

(PERT average = (lowest + 4 × most likely + highest) ÷ 6.) Example: average cost per attack ≈ 1.608 × $1,116,000 ≈ **$1,794,900**.

*Safety rules (S1-T5):* an impact of 0 gives exactly 0 loss; a negative, missing or infinite impact is **rejected** with a clear error instead of producing impossible numbers.

### Step 6: Play out 10,000 years
For each simulated year:
1. **λ rule v2 (RISK-T2, 4 December 2026):** the asset is broken into **at most once** in the year, with chance
   P = 1 − e^(−LEF) (the chance a random event with yearly rate LEF happens at least once). Before RISK-T2 the number
   of successful attacks N was drawn from a Poisson distribution, so LEF 4.275 meant 4 or 5 full losses of the same
   system every year; that is not realistic for one asset, so v2 counts at most one;
2. the year's loss = (0 or 1) × (one primary + one secondary loss draw), cut at the turnover cap when the
   customer gave a turnover band (one incident costs at most 50% of turnover, see `docs/v2_customer_rules.md`).

Example: with LEF 4.275, a year with **no** break-in happens in about e^(−4.275) ≈ **1.4%** of years, so P ≈ 98.6%.
The "other risks" scenarios (phishing, ransomware, …) follow the same rule since RISK-T3 (`scenarios-v2`): at most one
incident of each kind a year, chance 1 − e^(−λ), each incident cut at the same 50% turnover cap.
**Company-wide cap (RISK-T3):** when the turnover band is known, each simulated year's TOTAL (every asset + every
scenario) is cut at **100% of the band's turnover**; the expected loss is the average of those capped years.

**Shared incidents (RISK-T4, `shared-v1`, `crq-engine-v4`):** one incident can hit several systems in the same year.
CRQ builds groups automatically: assets running the **same product** (2 or more), and **inside the network**
(internal assets, remote-access/VPN assets, and the Ransomware and Stolen password scenarios). In a share of the
simulated years (product 50%, network 30%; heuristic defaults, changeable with `PUT /api/risk/shared`) the group uses
**one shared dice roll** instead of each member's own: every member whose yearly chance is above that roll is hit in
the same year. The shared roll *replaces* the member's own roll (never added), so each system is still hit at most once
a year, with exactly the same chance and cost as before: per-asset and per-scenario numbers do not change. Only company
totals (P50, P95, loss curve, and the capped average) change. Details and before/after figures:
[RISK-T4](evidence/RISK/RISK-T4-shared-incidents.md).

The random numbers are **seeded** from the asset and its inputs, so the same inputs always give exactly the same 10,000 years (reproducible results).

---

## 4. The results

| Figure | Meaning | Example (Partner File Exchange) |
|---|---|---|
| **ALE**: annual loss expectancy | The **average** yearly loss over the 10,000 years | **$7,687,256** |
| **P50**: typical year | Half of the years lose less than this | $6,959,329 |
| **P95**: bad year | Only 1 year in 20 loses more than this | $16,053,296 |
| **Loss exceedance curve** | For each amount, the chance that a year's loss is **above** it | see below |

**Check against the formula:** ALE should be close to LEF × average cost per attack = 4.275 × $1,794,900 ≈ $7,673,197. The simulation gives $7,687,256, a 0.2% difference, which is normal random variation for 10,000 years.

**Reading the curve** (selected points):

| Yearly loss above | Chance |
|---|---|
| $0 | 98.6% |
| $3.96 million | 80% |
| $5.93 million | 60% |
| $8.12 million | 40% |
| $11.03 million | 20% |

**Why not only the average?** "Average $7.7 million per year" hides the spread. For assets with rare attacks the gap is bigger: if an attack happens in only 1 year out of 4, the typical year (P50) is **$0**, yet a bad year can be very expensive. Showing P50, P95 and the curve tells the whole story.

**Company totals:**
- Company **ALE** = the sum of the asset ALEs (averages can be added).
- Company **P50, P95 and curve**: CRQ adds every asset's loss **inside each simulated year** (year 1 of asset A + year 1 of asset B + …), then reads the figures from those 10,000 totals (since S1-T7).

---

## 5. Why P95 values cannot be added

**Small example.** A company has 10 shops. Each has a 3% chance per year of a loss.
- Each shop alone: 97% of years have no loss, so its **P95 = $0**.
- Adding the shops' P95s gives **$0**, which says a bad year costs the company nothing.
- In reality, the chance that **at least one** shop has a loss in a year is 1 − 0.97¹⁰ ≈ **26%**. So in a bad year the company certainly loses money: its true P95 is **above $0**.

**Real example (demo company, S1-T7).** Adding the asset P95s gave **$42.9 million**; the correct company P95 (adding losses year by year) is **$31.2 million**. Adding overstated the bad year by 38%, because the assets' bad years rarely happen in the same year.

So adding P95s can be wrong **in either direction**. The rule: **add the losses year by year first, then take the P95.**

---

## 6. Limits and assumptions

Being honest about these is part of the method.

| # | Assumption or limit | Why it matters | Plan |
|---|---|---|---|
| 1 | **EPSS is a 30-day probability**, used here as "chance an attempt succeeds" | It is a reasonable signal, not a measured success rate | Stage 4 shows the conversion as a labelled heuristic |
| 2 | **TEF base values** (1.2 / 0.6 / 0.2, ×1.5, ×2.5) are expert guesses | They are not measured for each company | Stage 4: documented sources; the user can override them |
| 3 | **Vulnerability is kept between 1% and 95%** | The 1% floor gives assets with no CVEs a small risk | Stage 4 replaces the hidden floor with an explicit "residual risk" scenario |
| 4 | **All attacks in one year cost the same amount** (N × one draw) | Real attacks vary in size | Stage 4 draws a separate cost for each attack |
| 5 | **Shared incidents are a simple rule** (RISK-T4): groups by same product and "inside the network", with guessed strengths (50% / 30%) | Real spread depends on network layout and admin accounts CRQ does not know | Strengths can be changed per company (`PUT /api/risk/shared`); a group's total is not capped per incident, only each system and the year |
| 6 | **Unknown CVSS uses the neutral 5.0** | Better than 0 ("harmless"), but still a guess | Shown as unknown on the dashboard |
| 7 | **CVSS source choice:** NVD's own score over the vendor's | Example: CVE-2023-4966 (Citrix Bleed) is 9.4 from Citrix but **7.5 from NVD**; CRQ uses 7.5 | **Decided by Naman (2026-11-25): keep NVD's own score.** It is the official, neutral source, so the rule is the same for every CVE. The effect on money is small (about 8% here), and truly dangerous weaknesses are caught by KEV (×2.5) anyway |
| 8 | A brand-new CVE whose EPSS download failed starts at **EPSS 0** | Could understate its risk until the next successful refresh | Stage 3 (threat-intel work) |
| 9 | **Business impact is the company's own estimate**, and the cost ranges (0.25× to 2.5×) are fixed multiples of it | Results are only as good as this number | Risk engine v2 (Stage 4) uses the company's own lowest / most likely / highest amounts |
| 10 | **10,000 simulated years** | Average and P95 are stable to well under 1%; extreme tails (the curve's last point) are noisier | Stage 4 reports the simulation error |
| 11 | **Only listed CVEs** | Unknown or unlisted weaknesses are not included | Stage 3 adds version-based CVE matching |
| 12 | **Demo mode** numbers move because of **simulated** events | They are not real threat activity; the dashboard shows "DEMO DATA" | Real mode is the default |
| 13 | **Many CVEs on one product push λ to its ceiling.** 1 − Π(1 − EPSS) treats each CVE as an independent door, and one CVE with EPSS ≈ 1 already gives the 95% cap; λ above 1 means several full breaches of the same asset a year | On the real data 5 of 11 assets sit on the ceiling (e.g. an internal wiki at 1.4 breaches a year, ₹6.9 crore) | Options for a λ rule v2 in [RISK-T1](evidence/RISK/RISK-T1-wiki-figure.md); Naman decides. Until then, use the λ override where you know your history |

---

## 7. What changed from the original demo

| Bug | Problem in the original demo | Fix | Task |
|---|---|---|---|
| R01 | A CVE listed twice counted twice; CVE order changed results | Each CVE once, sorted | S1-T6 |
| R02 | Business impact 0 crashed the program | 0 gives 0 loss | S1-T5 |
| R03 | Negative impact gave negative losses | Rejected with a clear error | S1-T5 |
| R04 | CVSS v4.0-only scores read as **0** | Newest version first; unknown is unknown | S1-T8 |
| R05 | A failed download still looked fresh | Last success stored separately from last try | S1-T9 |
| R06 | Demo drift moved the numbers but not the curves | Numbers and curve always move together | S1-T7 |
| R07 | Fake demo events were **saved into the real data** | Demo uses a separate database and memory only | S1-T3 |
| R08 | Company P95 was the sum of asset P95s | Losses added year by year, then P95 | S1-T7 |
| R09 | A browser connecting during an update could crash live updates | Safe copy of the browser list | S1-T10 |
| R10 | "Last updated" changed without new data | Only real downloads change it | S1-T9 |
| R11 | A browser that failed to connect stayed in the list forever | Always removed | S1-T10 |

Every fix has automated tests (73 in total at the end of S1-T12), including property tests that check rules
against hundreds of random inputs.

---

## Glossary

| Term | Meaning |
|---|---|
| **CVE** | A public ID for a known software weakness, e.g. CVE-2021-44228 (Log4Shell) |
| **EPSS** | Exploit Prediction Scoring System: chance a CVE is exploited in the next 30 days |
| **KEV** | CISA's Known Exploited Vulnerabilities list |
| **CVSS** | Common Vulnerability Scoring System: severity from 0 to 10 |
| **FAIR** | Factor Analysis of Information Risk, the standard approach CRQ follows: risk = how often × how much |
| **TEF / LEF** | Threat / Loss Event Frequency: attempts and successful attacks per year |
| **PERT** | A distribution built from lowest, most likely and highest values |
| **Poisson** | A distribution for how many times a random event happens in a period |
| **Monte Carlo** | Estimating something by simulating many random possibilities |
| **ALE** | Annual loss expectancy: the average yearly loss |
| **P50 / P95** | The yearly loss that 50% / 95% of years stay below |
| **Loss exceedance curve** | Chance that a year's loss is above each amount |

---

## Review by Naman

**How to review:** read the document from top to bottom. Note every sentence you don't understand, or any
place where you would hesitate to explain it to a friend. Tell Claude the section number and the sentence;
Claude rewrites it until it is clear. Finish when you can explain the 5-minute version without reading it.

**Decision to make:**
- [x] **CVSS source** (section 6, item 7): **decided 2026-11-25: keep NVD's own score** (not the highest
  score listed). Reason: one neutral, official rule that customers and auditors can check. A later stage may
  *show* the vendor's score next to it, but the maths keeps using NVD's.

**Questions to practise (interview preparation):**
1. Why use a Monte Carlo simulation instead of one formula?
2. What is the difference between ALE and P95? Why show both?
3. Why can't you add P95 values across assets?
4. What does EPSS measure, and what is its main limit here?
5. How do you know the results are reproducible?

**Review notes:** *(to be filled in during the review)*
