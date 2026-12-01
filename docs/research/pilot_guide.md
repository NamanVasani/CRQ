# S10-T2 · Pilot guide (2 weeks per pilot)

A **pilot** is a real person using CRQ on their own (or anonymised) data, with your help. You want to see what they
*do*, not only what they *say*.

## Rules

1. **Their data stays with them.** CRQ runs on **their** laptop ([`INSTALL.md`](../INSTALL.md)), or they use the
   anonymiser below. Never copy their inventory to your machine, to Git, or to the public demo.
2. **Local AI only.** Keep the default (no cloud AI keys). Leave `SENTRY_DSN` empty on pilot machines.
3. **No promises about money.** A pilot is free.

## Day 1 · Setup (30 minutes, sitting with them)

1. Install CRQ on their laptop with the steps in [`INSTALL.md`](../INSTALL.md), and open `http://127.0.0.1:8002`.
2. They create their own organisation and account.
3. They download the CSV template (Inventory → CSV template) and fill it in, or use the guided questionnaire.
4. **If they want to share their file with you** (to get help with errors), they first anonymise it:

   ```bash
   .venv/bin/python -m app.inventory.anonymise my_assets.csv shared.csv --key my_key.csv
   ```

   `shared.csv` has "Asset 1", "Owner A" instead of real names, but keeps software and ₹ numbers.
   `my_key.csv` holds the real names: **it stays on their laptop**.
5. They import the file and look at the dashboard.

## During the 2 weeks

- **Day 3:** a 5-minute call: "What did you try? Where did you get stuck?"
- **Day 7:** they download one PDF report (English, Hindi or Gujarati).
- **Day 14:** fill in the feedback form below together (15 minutes).

Count real use: how many days did they open CRQ? Did they come back without being asked?

## Feedback form (copy into `pilots.md`)

1. Which screen did you use most? Which one never?
2. What confused you? (Show me where.)
3. Which ₹ number did you trust least, and why? Did "Explain this number" help?
4. Did any finding look wrong (a false alarm or a missed hole)?
5. What did you do differently because of CRQ? (A fix, a budget talk, a report to the owner?)
6. What is the one thing that would make you use it every week?
7. Would you be sad if CRQ disappeared tomorrow? (very / a bit / not at all)
8. Would you pay for it? How much per month feels fair?
