# CRQ user guide

CRQ answers three questions for a company: **How much could cyber attacks cost us per year, in ₹? Which weaknesses
matter most? What should we fix first with our budget?** It advises only: it never scans or changes your systems.

Install first: [INSTALL.md](INSTALL.md). Then open **http://127.0.0.1:8002** and log in.

## 1. Fill in your inventory

*Inventory* (lower on the dashboard) is the list CRQ works from. For each **asset** (a system: website, mail server,
laptop group, database …):

- **Software and version** (e.g. Apache Tomcat 9.0.70). Don't know the version? Choose "I don't know": CRQ counts it
  as **possibly affected**, never as safe. *"Don't know your software versions? Answer a few simple questions"* helps.
- **Loss if hacked**: a rough low / likely / high ₹ amount (downtime, data loss, fines, reputation).
- Internet-facing or not, and how important it is.

Many assets at once: *Inventory → template.csv*, fill it in a spreadsheet, then import it. Each row is checked and
problems are listed by row. *What to fill in next* at the top shows the gaps.

## 2. Read the dashboard

| Card | Meaning |
|---|---|
| **Expected loss per year** | the average loss over 10,000 simulated years (± shows the small wobble from randomness) |
| **Bad year (P95)** | 1 year in 20 is worse than this; plan your reserves with it |
| **Typical year (P50)** | half of all years lose less than this |
| **Highest-risk asset** | the asset with the biggest expected loss |
| **Chance of a yearly loss above an amount** | read off "how likely is a loss above ₹X in a year?" |
| **Assets by expected loss** | where the money is at risk |

Click **Explain this number** on any ₹ figure: CRQ shows how it was calculated, step by step, with its inputs.
The method is in [methodology.md](methodology.md).

## 3. Findings: which weaknesses affect you

*Findings* lists each known weakness (CVE) on your software, with:
**KEV** (attackers use it now), **EPSS** (chance of an attack in the next 30 days), **CVSS** (severity out of 10),
the CRQ model's chance (see the [model card](../ml/models/model_card.md)), and CRQ's **label** with its reason:
*affected*, *possibly affected* (e.g. the version is unknown) or *not affected*. Only affected and possibly affected
findings count in the ₹ figures. **In plain words** writes 2–3 sentences about one finding, in English, Hindi or Gujarati.
Every number in them is checked against the facts; otherwise a template is used.

*Software CRQ can't check automatically* lists names it doesn't recognise, with "did you mean …?" suggestions.

## 4. Plan what to fix

- **Budget planner: what should I fix first?** Enter a budget (e.g. 2,00,000). CRQ picks the fixes and protections
  that remove the most expected loss for that money, and shows the ₹ before and after.
- **Your protections (controls)**: MFA, backups, EDR … and how much they reduce risk.
- **Risks that are not software bugs** (scenarios): ransomware, phishing, insider mistakes and similar.
- **Which guess matters most? (tornado chart)**: which of your estimates changes the result most, so you know what
  to estimate more carefully.

## 5. Share and keep records

- **Report**: a print-ready page; use the browser's *Print → Save as PDF*. "Report with this plan" adds the budget plan.
- **Exports**: findings, results and inventory as CSV or JSON.
- **Assessment history**: *Save a snapshot now* freezes today's numbers; compare two snapshots later.
- **Audit log**: who changed what, and when.

## 6. Alerts

*Exploit alerts*: when attackers start using a weakness that affects your software (new on the CISA KEV list),
CRQ alerts you once, on screen and, if you set it up, by e-mail or Telegram (*Send alerts to my e-mail*,
*Link my Telegram*, then *Send a test message*).

## 7. People, roles and security

- **Roles:** *owner* (everything, including people), *analyst* (can change data), *viewer* (read only).
- *People in this organisation*: owners invite people with a role; the invited person uses the code when creating
  their account. One person can belong to several organisations and switch between them.
- *Security: two-factor log-in*: use an authenticator app; keep the recovery codes somewhere safe.
- *Make a backup now* (installation owner) and the backup commands in [INSTALL.md](INSTALL.md#backups).

## 8. Words used in CRQ

| Word | Meaning |
|---|---|
| CVE | an ID for one known software weakness |
| KEV | CISA's list of weaknesses attackers are using right now |
| EPSS | the chance a weakness is attacked in the next 30 days |
| CVSS | how severe a weakness is, 0–10 |
| λ (lambda) | how many successful attacks per year CRQ expects for an asset |
| ALE | expected (average) loss per year |
| P95 / P50 | the bad-year / typical-year loss |
