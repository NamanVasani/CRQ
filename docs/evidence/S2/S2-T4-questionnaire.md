# S2-T4 evidence: guided questionnaire ("self-reported")

**Date:** 26 November 2026 · **Branch:** `s2-t4-questionnaire`

## What was built

- **Where:** a "Don't know your software versions? Answer a few simple questions" panel in the Inventory card. It also works through the API: `GET` / `POST /api/inventory/questionnaire`.
- **7 questions**, all in plain words. Each has fixed answers, and the first answer is always "no".

| Question | Creates (if not "no") |
|---|---|
| Do you use Tally for accounts? Which version? | Accounts computer (Tally): critical, internal |
| Is your website built on WordPress? | Company website: high, internet-facing |
| Which Windows do staff computers use? | Staff computers: high, internal |
| Where is your company email? | Company email: high, internet-facing |
| Do staff connect to office computers from outside? | Remote access (AnyDesk / TeamViewer / RDP / VPN): critical, internet-facing |
| Do customers pay you online? | Online payments (Razorpay / PayU / other): critical, internet-facing |
| Do you keep customer or business data in a database server? | Business database (MySQL / SQL Server / PostgreSQL / unknown): critical, internal |

- **Labels and warnings:**
  - Every row created is labelled **self-reported**, and editing it later keeps that label.
  - "I don't know the version" saves the software with an unknown version and a warning.
  - No loss estimate is asked here; S2-T5 shows it as missing.
- **Same checks and all-or-nothing saving:** a wrong answer, an unknown question, or answering the same question twice (the asset already exists) saves nothing.

## Checks

```
.venv/bin/python -m pytest -v -k questionnaire   → 7 passed (6 API + 1 browser)
.venv/bin/python -m pytest -q                    → 111 passed
```

In the browser test, a hidden Chromium chooses "TallyPrime 5.x" and submits. The row "Accounts computer (Tally) · Tally Solutions TallyPrime 5 · no estimate yet · self-reported" appears.

## Answer to "Understand it"

**Why "self-reported":** an imported list usually comes from an IT person or a tool. A questionnaire answer is the owner's best memory ("I think it's Windows 10"). Labelling it lets later stages:
- show wider uncertainty,
- ask the customer to confirm,
- never present a guess as a fact.
