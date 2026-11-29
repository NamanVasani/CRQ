# S9-T3 evidence: public demo (demo mode, HTTPS, nightly reset)

**Date:** 29 November 2026 · **Branch:** `s9-t3-demo`

## Live link

⏳ **Waiting for Naman**: Oracle Cloud sign-up and deploy (guide: [`docs/deploy/ORACLE_DEMO.md`](../../deploy/ORACLE_DEMO.md)).
Put the link here when it works: `https://….duckdns.org`

## What was built (everything except the sign-up and the deploy)

- **Public demo switch `CRQ_PUBLIC_DEMO=on`** (`app/demo/public.py`). CRQ **refuses to start** with it unless
  `DATA_MODE=demo` (checked in `app/config.py`, before any database is opened): real data can't go online by mistake.
- **Shared visitor log-in:** `demo@crq.example` (role **analyst** of the fictional Evergreen company; password from
  `CRQ_DEMO_PASSWORD`, public on purpose). Made at start-up if missing. The log-in page shows it and fills it in;
  the "Create account" button is hidden.
- **Switched off in the public demo (403 for everyone):** sign-up, 2FA set-up (it would lock the shared log-in),
  alert channels and test messages (no messages to strangers), backups, new organisations, invitations, member changes.
  Looking around, the planner, scenarios, inventory changes, reports and explanations all work.
- **Nightly reset:** `python -m app.demo.reset` deletes the demo database and makes it again (fictional company +
  demo log-ins). It refuses unless `DATA_MODE=demo`, and refuses any file that is the real database or is named
  `evergreen.db`. `deploy/demo/reset-demo.sh` runs it (stop CRQ → reset → start CRQ); a cron line runs it nightly.
- **Server files (`deploy/demo/`):** compose with **CRQ** (no port of its own, demo mode, AI off, read-only, 1 GB limit)
  and **Caddy** (only ports 80/443; free HTTPS from Let's Encrypt; its log drops visitors' IPs and cookies);
  `demo.env.example` (domain, demo password, optional Sentry); `demo.env` is ignored by Git and by Docker.
- **Behind Caddy:** CRQ trusts Caddy's "the visitor used HTTPS" note (`FORWARDED_ALLOW_IPS`), so cookies are
  Secure, the live updates use `wss://`, and the "same website" check works.
- **Guide:** `docs/deploy/ORACLE_DEMO.md`: Oracle Always Free sign-up (Mumbai/Hyderabad, never upgrade, ₹1 budget alert),
  Ampere VM, opening ports 80/443 (Oracle + server firewall), DuckDNS name, Docker, read-only **deploy key** for the
  private repo, start, nightly cron, update, switch off.

## Real run on the Mac (Docker via Colima): CRQ + Caddy with HTTPS

Same `deploy/demo/docker-compose.yml`, domain `localhost` (Caddy then uses its own test certificate instead of
Let's Encrypt), Caddy on a temporary test port 18443 instead of 80/443. Your CRQ on port 8002 was not touched.

```
crq      Up (healthy)   8002/tcp            ← no port on the computer
caddy    Up             127.0.0.1:18443->443/tcp
GET  https://localhost:18443/login        → 200, strict-transport-security: max-age=31536000
GET  /api/auth/status                     → {"signup_open":false,"demo_login":{"email":"demo@crq.example",...}}
content-security-policy … connect-src 'self' wss://localhost:18443   ← CRQ knows it is behind HTTPS
```

In a real browser (Chromium, Playwright):

| Check | Result |
|---|---|
| open `/` | sent to the log-in page; hint "Public demo with a made-up company (reset every night) …"; e-mail filled in; "Create account" hidden |
| log in | dashboard of Evergreen Infotech Solutions, "DEMO DATA · SIMULATED EVENTS" badge, role analyst |
| live updates | WebSocket `wss://localhost:18443/ws` connected |
| cookies | `crq_session` Secure + HttpOnly; `crq_csrf` Secure |
| backup / 2FA set-up / Telegram link from the page | 403 "switched off in the public demo: …" (all three) |

Nightly reset, for real:

```
before: assets 1  users 2          ← a "visitor" deleted 10 of the 11 assets
./reset-demo.sh → "Demo database demo.db made fresh from the fictional data" · "demo reset: done"
after:  assets 11 users 2, health=healthy, https …/login → 200
```

Safety, for real, inside the container:

```
DATA_MODE=real (public demo on)  → ValueError: CRQ_PUBLIC_DEMO=on needs DATA_MODE=demo … (exit 1)
DATA_MODE=real (public demo off) → refusing: DATA_MODE is not demo … (exit 2)
```

All test containers and volumes were removed afterwards.

## Tests

`tests/test_public_demo.py` (24): refuses real data (also in a fresh process), shared log-in is an analyst of org 1,
log-in hint only in the public demo, 14 switched-off changes, visitors can still look and play, nothing changes when
the switch is off, reset makes a fresh demo database, reset never touches real data (also the command), server files.

## Your part (waiting for Naman)

1. Oracle Cloud Free Tier sign-up, the VM, ports, DuckDNS, deploy key and start: `docs/deploy/ORACLE_DEMO.md` steps 1–7.
2. Open the link on your phone; the next morning check that your changes are gone (`tail ~/crq-demo-reset.log`).
3. Put the link in the "Live link" section above.

**Understand it:** strangers will click everything, so the demo resets every night: tomorrow it is clean again,
whatever happened today.
