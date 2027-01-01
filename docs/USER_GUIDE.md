# CRQ user guide

CRQ answers three questions for a company: **How much could cyber attacks cost us per year, in ₹? Which weaknesses
matter most? What should we fix first with our budget?** It advises only: it never scans or changes your systems.

Install first: [INSTALL.md](INSTALL.md). Then open **http://127.0.0.1:8002** and log in.

## How the screen is organised

The menu on the left (on a phone: the ☰ button) has six screens. The address remembers the screen (e.g. `#actions`), so
refreshing the page or pressing Back keeps you where you were.

| Screen | What you do there |
|---|---|
| Dashboard | see your expected loss this year in ₹ and its level, the one thing to do first, all your systems and the top 3 fixes |
| My Business | tell CRQ what you use: **Answer simple questions**, **Pick from list** or **Upload Excel or CSV** (start from the sample file) |
| Action Plan | what to fix, best first, with cost, time and ₹ saved; **Mark done** asks for the new version; good habits for staff are at the end; **Print as checklist** lists every task, with the steps of the ones you opened |
| Alerts | programs you use with a problem that attackers are using worldwide. It does not mean your business was attacked |
| Reports | a 1-page owner summary, an IT detail report and an insurer / bank report (answer **Questions insurers ask** first), and your readiness for Indian and global rules |
| Settings | business details (turnover makes the ₹ figures fit you), password, 2-step login, e-mail alerts, your team, your data |

**How we calculate** (link on the Dashboard) lists every input and where it came from.

The level and the task costs are explained in [v2_customer_rules.md](v2_customer_rules.md). The readiness bars are a
**readiness indicator from your own answers, not a certification**.

## The first 10 minutes

1. Create an account. The Dashboard shows three steps and one button.
2. **My Business**: add your software. The yellow bar at the top then says how many systems CRQ has.
3. Press **See what to fix first**. Do the first task and press **Mark done**.
4. Add your yearly turnover in Settings, so the ₹ figures fit your size.

## More background (for IT people)

The sections below explain the terms and calculations behind the reports. Some describe expert screens that are no
longer in the menu.

## My assets

The list CRQ works from. For each **asset** (a system: website, mail server, laptop group, database …):

- **Software and version** (e.g. Apache Tomcat 9.0.70). Don't know the version? Choose "I don't know": CRQ counts it
  as **possibly affected**, never as safe. *"Don't know your software versions? Answer a few simple questions"* helps.
- **Loss if hacked**: a rough low / likely / high ₹ amount (downtime, data loss, fines, reputation).
- Internet-facing or not, and how important it is.

Many assets at once: download the sample Excel (or CSV) file, fill it in, then upload it. Each row is checked and
problems are listed by row. Excel can change a version like 10.10 into 10.1: CRQ then leaves it empty and says so (the
sample file's Version column is set to Text, which avoids this). Old .xls files, files with a password and PDFs cannot be read.

Stopped using something? Press **I don't use this** next to it in My Business (or in the Dashboard's full list). Its tasks and
alerts go away and the ₹ figure is worked out again. **Undo** is offered for a minute. **How complete is your list? (data quality)** at the top shows the gaps under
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
