# Choosing a license for CRQ (your decision, Naman)

**Today:** the repo is private and has **no license**. With no license, the law says "all rights reserved": nobody may
copy, change or reuse the code, even if they can see it. That is the safest default while you decide.

A license matters only when you make the code **public** (or give it to someone). It answers three questions:
1. May others **use** CRQ?  2. May they **change** it and **sell** or **host** it?  3. Must they **share** their changes?

> This is plain-words background, not legal advice. For a company with paying customers, a short chat with a lawyer
> (or a CA friend who knows IP) is worth it before choosing.

## The three options

### 1. MIT: "do anything, just keep my name on it"

- Anyone may use, change, sell and host CRQ, even inside a closed, paid product, **without sharing their changes**.
- They must keep your copyright notice. You give no warranty.
- **Good for:** the most users, CV and GitHub stars, easiest for companies to adopt (their lawyers know it).
- **Risk:** a bigger company can take CRQ, host it as a paid service and owe you nothing.
- Used by: React, Rails, many small tools. (Chart.js, which CRQ includes, is MIT.)

### 2. AGPL-3.0: "free, but share alike, even when hosted"

- Anyone may use, change and sell CRQ, **but** if they give it out **or run it as a website/service for others**,
  they must publish **their whole changed source code** under AGPL too.
- **Good for:** open source that a competitor can't quietly turn into a closed paid service. You (as the owner of all
  the code) can still sell **separate commercial licenses** to companies that don't want AGPL ("dual licensing").
- **Risk:** some companies' rules forbid AGPL software, so fewer companies try it. To keep dual licensing possible,
  outside contributors must agree to it (a "CLA"); otherwise you need their permission.
- Used by: Grafana, Mastodon, Nextcloud-style products.

### 3. Source-available (e.g. Business Source License 1.1, PolyForm Noncommercial, Elastic License 2.0)

- People may **read** the code and use it under limits you choose, for example "free for small companies and
  non-commercial use; no competing hosted service". Some (BSL) turn into a normal open-source license after a few
  years.
- **Good for:** showing the code (CV, trust, audits by customers) while keeping the right to charge for commercial use.
- **Risk:** it is **not "open source"** in the official sense; some developers and companies avoid it, and the
  terms are less familiar. Contributions from others are rarer.
- Used by: Sentry (FSL), MariaDB MaxScale (BSL), Elasticsearch (Elastic License, alongside other options).

## Side by side

| | MIT | AGPL-3.0 | Source-available |
|---|---|---|---|
| Others may use it for free | yes | yes | within your limits |
| A competitor may sell a closed hosted copy | **yes** | no (must share code) | no |
| Companies adopt it easily | easiest | some avoid it | some avoid it |
| You can still sell commercial licenses | not really needed | **yes** (dual licensing) | **yes** |
| Counts as "open source" | yes | yes | **no** |
| Good for CV / GitHub | very | very | good |

## Questions to help you decide

1. **Do you want to charge money for CRQ later?** If yes, MIT makes that harder (anyone can host it for free);
   AGPL + commercial licenses or source-available keep that door open.
2. **Is the main goal now your CV and getting users?** MIT or AGPL: both are real open source.
3. **Would it hurt if a bigger company copied it as a paid service?** If yes, avoid MIT.
4. **Will others contribute code?** With AGPL dual licensing or source-available, ask them to sign a simple CLA.

A common path for a small product: **AGPL-3.0 now**, commercial licenses for companies that want something else.

## What to do once you decide

Tell Claude your choice. Claude then adds the `LICENSE` file with the exact official text, a "License" line in the
README and a short header note, in its own PR. Making the repo public is a separate step that **you** do
(GitHub → Settings → Danger zone → Change visibility), and it also makes sense to publish the Docker image then.
Before making it public, check that no secrets were ever committed (Claude can scan the whole Git history for you).
