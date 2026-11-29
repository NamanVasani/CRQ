# S8-T2 evidence: Telegram and e-mail delivery

**Date:** 29 November 2026 · **Branch:** `s8-t2-delivery`

## What was built

- **Migration 0017** (working downgrade): two new, empty tables.
  - `alert_channels`: where ONE user wants ONE organisation's alerts: `telegram` (a chat id) or `email`
    (their log-in address). No token or key is stored here.
  - `alert_deliveries`: one row per alert per channel, written **before** sending. Its unique key
    (alert, channel) makes a second send to the same place impossible.
- **`app/services/delivery.py`** and a new last step **"send"** in the daily job (after "alerts"):
  - **Telegram** through your own free bot (Bot API `sendMessage`);
  - **e-mail** through Brevo's free plan (300 a day; transactional e-mail API);
  - **no duplicates:** re-running sends nothing new. A failed send (e.g. no internet) is retried by the
    next runs, at most 3 times. If CRQ stops in the middle of a send, that one is **not** retried:
    a missed message is better than a duplicate (the alert is still on the dashboard);
  - only alerts created **after** a channel was chosen are sent to it (no flood of old alerts);
  - only to people who are **still members** of the alert's organisation.
- **Minimum content** (golden rule 3): the CVE, the asset names and a link. Never ₹ figures, software
  versions or reports.
- **Keys only in `.env`** (or the environment), read when needed, never stored, logged or shown:
  `CRQ_TELEGRAM_BOT_TOKEN`, `CRQ_BREVO_API_KEY`, `CRQ_BREVO_SENDER`, `CRQ_PUBLIC_URL` (the link).
  Error messages replace any key with `***`. `.env.example` lists the names with empty values.
- **Each user chooses** (any role, viewers too: it's their own inbox or phone), in the "Exploit alerts" card:
  - "Send alerts to my e-mail" (their log-in address only, so CRQ can't be used to e-mail strangers);
  - "Link my Telegram": CRQ shows a one-time code; the user sends `/start <code>` to the bot; CRQ finds
    that message and saves the chat. This proves the chat is really theirs. Codes expire after 15 minutes;
  - "Send a test message" (at most 5 per 15 minutes) and "Stop".
  - Every choice and test is in the audit log (`alert.channel_set`, `alert.channel_test`, `alert.channel_remove`).
- **By hand:** `.venv/bin/python -m app.services.delivery send` sends what is due and prints the counts.

## Real run (temporary database; the sender replaced by a stand-in, no keys yet)

```
$ python -m app.services.delivery send   (no keys in .env yet)
sent 0, failed 0, waiting for set-up 1
 - 1 alert message(s) waiting: their channel's key is not in .env yet
$ python -m app.services.delivery send   (keys set; sender replaced by a stand-in that records the message)
sent 1, failed 0, waiting for set-up 0
$ python -m app.services.delivery send   (again)
sent 0, failed 0, waiting for set-up 0
message that would be e-mailed:
 subject: CRQ alert: CVE-2021-44228 is being exploited
 CRQ alert: CVE-2021-44228 has just been added to CISA's list of weaknesses attackers are using now.
 It matches: Logistics Customer Portal.
 Details and what to do: http://127.0.0.1:8002/#kev-alerts
```

**Not yet done with a real phone:** that needs your bot token and Brevo account (see below). Nothing
was faked as "arrived".

## Tests (`tests/test_delivery.py`, 14 tests, + 1 migration test)

- each alert is sent once; running again (CLI, job step) sends nothing; the alert shows "1 message sent";
- the message has the CVE, asset name and link, and **no** ₹, version or product details;
- Telegram linking with a one-time code (wrong / used codes refused), then delivery to that chat;
- a failing send is retried 3 times then given up; fail once → sent exactly once;
- without the key in `.env` the message waits, and goes out once the key is there;
- **keys never appear** in API answers, errors, the audit log or any alert table;
- no old alerts to a new channel; only the right org's alerts; nobody who left the org;
- test message: needs a channel, max 5 per 15 minutes, all in the audit log;
- a viewer sets their own channel only; the database refuses a second delivery row;
- **no tokens or keys in Git** (scans every tracked file for Telegram / Brevo key patterns, and `.env`);
- migration 0017: one delivery per alert per channel; downgrade keeps alerts and accounts.

## Your part (Naman) ⏳ waiting for you

1. **Telegram bot (free, 2 minutes):** in Telegram open **@BotFather** → `/newbot` → pick a name → copy
   the token into `.env` as `CRQ_TELEGRAM_BOT_TOKEN=...`.
2. **Brevo (free plan):** sign up at brevo.com → *Senders & IP* → add and verify your sender address →
   *SMTP & API* → *API keys* → create one. In `.env`: `CRQ_BREVO_API_KEY=...` and `CRQ_BREVO_SENDER=you@...`.
3. Restart CRQ. In the "Exploit alerts" card press **Link my Telegram**, send the code to your bot, press
   **I sent it**, then **Send a test message**. Check it arrives on your phone.
4. Run `.venv/bin/python -m app.services.delivery send` twice: the second run must say `sent 0`.
5. Save a screenshot of the message **with the token hidden** as `docs/evidence/S8/S8-T2-telegram.png`.

**Understand it:** why are duplicate alerts harmful?
(People learn to ignore a channel that repeats itself: after a few duplicates, the one real alert is
skipped too. That is "alert fatigue". One message per new problem keeps every message worth reading.)
