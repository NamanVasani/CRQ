# CRQ user guide

CRQ answers three questions for a company: **How much could cyber attacks cost us per year, in ₹? Which weaknesses
matter most? What should we fix first with our budget?** It advises only: it never scans or changes your systems.

Install first: [INSTALL.md](INSTALL.md). Then open **http://127.0.0.1:8002** and log in.

## How the screen is organised

The menu on the left (on a phone: the row at the top) has one entry per **module**. Each module opens with a blue
box: **What is this?** and **What should I do here?** Any technical word has a small **ⓘ**: hover it for a one-line
meaning, or click it to open the **Glossary**. The address remembers the module (e.g. `#money`), so refreshing the
page keeps you where you were.

| Module | What you do there |
|---|---|
| ★ Start here | read your ₹ summary and follow the Getting started list |
| 1 My assets | list your systems and the software on them |
| 2 Weaknesses found | see which known weaknesses match your software |
| 3 Money at risk | read the ₹ figures, the loss curve, the scenarios and the tornado chart |
| 4 My protections | answer yes/no questions about what you already do |
| 5 Plan & budget | let CRQ pick the best fixes for your budget |
| 6 History & reports | save snapshots, compare them, print the report, download your data |
| 7 Alerts | choose where alerts about newly attacked weaknesses reach you |
| 8 Team & security | people and roles, two-factor log-in, audit log, backups |
| ? Glossary | short meanings of every technical word |

## ★ Start here

Three lines on what CRQ does, then **your cyber risk in rupees**: the expected loss per year, the 1-in-20 bad year
and your top 3 risky assets. Click any ₹ figure to see how it was calculated.

The **Getting started** checklist ticks itself when CRQ sees each step done:

1. add your assets and software (*My assets*),
2. answer the protections questions (*My protections*),
3. save a snapshot (*History & reports*),
4. turn on two-factor log-in (*Team & security*),
5. set up alerts by e-mail or Telegram (*Alerts*).

## 1. My assets

The list CRQ works from. For each **asset** (a system: website, mail server, laptop group, database …):

- **Software and version** (e.g. Apache Tomcat 9.0.70). Don't know the version? Choose "I don't know": CRQ counts it
  as **possibly affected**, never as safe. *"Don't know your software versions? Answer a few simple questions"* helps.
- **Loss if hacked**: a rough low / likely / high ₹ amount (downtime, data loss, fines, reputation).
- Internet-facing or not, and how important it is.

Many assets at once: download the template CSV, fill it in a spreadsheet, then upload it. Each row is checked and
problems are listed by row. **How complete is your list? (data quality)** at the top shows the gaps under
*What to fill in next*.

## 2. Weaknesses found

- **Threat data**: when CRQ last downloaded the public lists (KEV, EPSS, NVD).
- **Findings** lists each known weakness (CVE) on your software with CRQ's **label** and its reason: *affected*,
  *possibly affected* (e.g. the version is unknown) or *not affected*. Click a finding to see the evidence. Only
  affected and possibly affected findings count in the ₹ figures.
- *Software CRQ can't check automatically* lists names it doesn't recognise, with "did you mean …?" suggestions.
- **Your assets, their weaknesses and their cost** shows, per asset: **KEV** (attackers use it now), **EPSS** (chance
  of an attack in the next 30 days), **CVSS** (severity out of 10) and the **CRQ model**'s chance (see the
  [model card](../ml/models/model_card.md)). **In plain words** writes 2–3 sentences about one weakness, in English,
  Hindi or Gujarati. Every number in them is checked against the facts; otherwise a template is used.

## 3. Money at risk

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

## 4. My protections

Yes/no questions: MFA, backups, EDR, patching … Each "yes" lowers the related risks by the factor shown
(× 0.3 = 70% lower). Change a factor if you know better (0 to 1).

## 5. Plan & budget

**Budget planner: what should I fix first?** Add each fix option with its cost and what it fixes (CVEs, protections).
Enter a budget (e.g. 2,00,000). CRQ picks the fixes that remove the most expected loss for that money and shows the ₹
before and after. "Report with this plan" adds the plan to the printable report.

## 6. History & reports

- **Saved snapshots**: *Save a snapshot now* freezes today's numbers; *Re-check* proves a snapshot still gives the
  same numbers; *Tornado* opens its tornado chart.
- **Compare two snapshots** (after you have two): the ₹ change per asset and why.
- **Printable report**: use the browser's *Print → Save as PDF*.
- **Downloads**: findings, ₹ results and inventory as CSV or JSON.

## 7. Alerts

*Exploit alerts (KEV)*: when attackers start using a weakness that affects your software (new on the CISA KEV list),
CRQ alerts you once, on screen and, if you set it up, by e-mail or Telegram (*Send alerts to my e-mail*,
*Link my Telegram*, then *Send a test message*). *Live events* shows the latest on-screen events.

## 8. Team & security

- **Roles:** *owner* (everything, including people), *analyst* (can change data), *viewer* (read only).
- *People in this organisation* (owners only): owners invite people with a role; the invited person uses the code
  when creating their account. One person can belong to several organisations and switch between them.
- *Two-factor log-in (2FA)*: use an authenticator app; keep the recovery codes somewhere safe.
- *Audit log*: who changed what, and when.
- *Make a backup now* (installation owner) and the backup commands in [INSTALL.md](INSTALL.md#backups).

## ? Glossary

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
