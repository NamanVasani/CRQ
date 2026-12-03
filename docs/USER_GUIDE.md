# CRQ user guide

CRQ answers three questions for a company: **How much could cyber attacks cost us per year, in ₹? Which weaknesses
matter most? What should we fix first with our budget?** It advises only: it never scans or changes your systems.

Install first: [INSTALL.md](INSTALL.md). Then open **http://127.0.0.1:8002** and log in.

## How the screen is organised

The menu on the left (on a phone: the row at the top) has one entry per **module**. Each module opens with a blue
box: **What is this?** and **What should I do here?** The address remembers the module (e.g. `#actions`), so
refreshing the page keeps you where you were. Since Customer UI v2 the menu shows **7 plain modules**: answers,
not maths. The detailed expert modules are hidden in the **Advanced view** (Settings → Advanced view; off by
default, remembered in your browser).

| Module | What you do there |
|---|---|
| 1 Dashboard | "Am I safe?": risk level Low / Medium / High, expected loss this year in ₹, biggest risk, quickest fix, what changed |
| 2 My Business | answer simple questions (website, accounts software, email, …) or upload a list; say what each thing would cost you if it stopped or leaked |
| 3 Action Plan | your to-do list, best first: cost, time and ₹ saved a year; optional budget; Mark done; Details shows the weakness IDs |
| 4 Security Habits | 14 yes/no questions, a score out of 100 and the ₹ each good habit saves |
| 5 Alerts | alerts in plain words when attackers start using a weakness in YOUR software, with what to do |
| 6 Reports & Compliance | 1-page summary (print / Save as PDF), progress over time, readiness for DPDP Act 2023, CERT-In and ISO 27001 basics |
| 7 Settings | password, two-factor log-in, where alerts reach you, your team, downloads, the Advanced view switch |

How the risk level, the Small / Medium / Large costs and the task costs are worked out:
[v2_customer_rules.md](v2_customer_rules.md). The compliance bars are a **readiness indicator from your own
answers, not a certification**.

## 1. Dashboard

The level (Low / Medium / High), one line "Expected loss this year ≈ ₹X" and the rule used (compared with your
turnover if you gave it in My Business). Three cards: **Biggest risk**, **Quickest fix** (least work that still
saves money) and **What changed recently**. The **Getting started** list ticks itself when CRQ sees each step done:
tell CRQ about your business, answer the security habits, save today's check, turn on two-factor log-in, set up alerts.

## Advanced view (for experts and IT people)

Switch it on in Settings. It adds these expert modules (the same as before v2) and the technical cards on the Alerts
page; every ₹ figure there can be clicked to see how it is calculated.

## My assets

The list CRQ works from. For each **asset** (a system: website, mail server, laptop group, database …):

- **Software and version** (e.g. Apache Tomcat 9.0.70). Don't know the version? Choose "I don't know": CRQ counts it
  as **possibly affected**, never as safe. *"Don't know your software versions? Answer a few simple questions"* helps.
- **Loss if hacked**: a rough low / likely / high ₹ amount (downtime, data loss, fines, reputation).
- Internet-facing or not, and how important it is.

Many assets at once: download the template CSV, fill it in a spreadsheet, then upload it. Each row is checked and
problems are listed by row. **How complete is your list? (data quality)** at the top shows the gaps under
*What to fill in next*.

## Weaknesses found

- **Threat data**: when CRQ last downloaded the public lists (KEV, EPSS, NVD).
- **Findings** lists each known weakness (CVE) on your software with CRQ's **label** and its reason: *affected*,
  *possibly affected* (e.g. the version is unknown) or *not affected*. Click a finding to see the evidence. Only
  affected and possibly affected findings count in the ₹ figures.
- *Software CRQ can't check automatically* lists names it doesn't recognise, with "did you mean …?" suggestions.
- **Your assets, their weaknesses and their cost** shows, per asset: **KEV** (attackers use it now), **EPSS** (chance
  of an attack in the next 30 days), **CVSS** (severity out of 10) and the **CRQ model**'s chance (see the
  [model card](../ml/models/model_card.md)). **In plain words** writes 2–3 sentences about one weakness, in English,
  Hindi or Gujarati. Every number in them is checked against the facts; otherwise a template is used.

## Money at risk

| Figure | Meaning |
|---|---|
| **Expected loss per year (ALE)** | the average loss over 10,000 simulated years (± shows the small wobble from randomness) |
| **1-in-20 bad year (P95)** | 1 year in 20 is worse than this; plan your reserves with it |
| **Typical year (median, P50)** | half of all years lose less than this |
| **Asset with the biggest risk** | the asset with the biggest expected loss |
| **Chance that one year's loss goes above an amount (loss curve)** | read off "how likely is a loss above ₹X in a year?" |
| **Risks that are not software bugs (scenarios)** | ransomware, phishing, stolen passwords and similar; edit them if you know better |
| **Which guess matters most? (tornado chart)** | which of your estimates changes the result most, so you know what to estimate more carefully (needs a saved snapshot) |

Click **any underlined ₹ figure**: CRQ shows how it was calculated, step by step, with its inputs.
The method is in [methodology.md](methodology.md).

## My protections

Yes/no questions: MFA, backups, EDR, patching … Each "yes" lowers the related risks by the factor shown
(× 0.3 = 70% lower). Change a factor if you know better (0 to 1).

## Plan & budget

**Budget planner: what should I fix first?** Add each fix option with its cost and what it fixes (CVEs, protections).
Enter a budget (e.g. 2,00,000). CRQ picks the fixes that remove the most expected loss for that money and shows the ₹
before and after. "Report with this plan" adds the plan to the printable report.

## History & reports

- **Saved snapshots**: *Save a snapshot now* freezes today's numbers; *Re-check* proves a snapshot still gives the
  same numbers; *Tornado* opens its tornado chart.
- **Compare two snapshots** (after you have two): the ₹ change per asset and why.
- **Printable report**: use the browser's *Print → Save as PDF*.
- **Downloads**: findings, ₹ results and inventory as CSV or JSON.

## Alerts (technical cards)

*Exploit alerts (KEV)*: when attackers start using a weakness that affects your software (new on the CISA KEV list),
CRQ alerts you once, on screen and, if you set it up, by e-mail or Telegram (*Send alerts to my e-mail*,
*Link my Telegram*, then *Send a test message*). *Live events* shows the latest on-screen events.

## Team, two-factor log-in and the audit log

- **Roles:** *owner* (everything, including people), *analyst* (can change data), *viewer* (read only).
- *People in this organisation* (owners only): owners invite people with a role; the invited person uses the code
  when creating their account. One person can belong to several organisations and switch between them.
- *Two-factor log-in (2FA)*: use an authenticator app; keep the recovery codes somewhere safe.
- *Audit log* (Advanced view): who changed what, and when. People, 2FA and backups are in Settings.
- *Make a backup now* (installation owner) and the backup commands in [INSTALL.md](INSTALL.md#backups).

## Glossary

The Glossary module explains every technical word in one line. The most common ones:

| Word | Meaning |
|---|---|
| CVE | an ID for one known software weakness |
| KEV | CISA's list of weaknesses attackers are using right now |
| EPSS | the chance a weakness is attacked in the next 30 days |
| CVSS | how severe a weakness is, 0–10 |
| λ (lambda) | how many successful attacks per year CRQ expects for an asset |
| ALE | expected (average) loss per year |
| P95 / P50 | the 1-in-20 bad-year / typical-year loss |
| Snapshot | a frozen copy of today's numbers and inputs, for comparing later |
