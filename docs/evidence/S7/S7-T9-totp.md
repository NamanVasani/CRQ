# S7-T9 evidence: two-factor log-in with an authenticator app (TOTP)

**Date:** 28 November 2026 · **Branch:** `s7-t9-totp` · **Added after S7-T8.**

## What was built

- **Setup (Security card, any logged-in person, for their own account).** "Turn on two-factor log-in"
  shows a **QR code** and the **secret as text**. The QR code is drawn by CRQ itself in Python (`segno`)
  as an SVG picture: no CDN, no QR website, the secret never leaves the computer. 2FA switches on only
  after the person types one correct 6-digit code from the app.
- **10 one-time recovery codes** (like `k7m2p-xq9ra`) are shown **once**, right after switching on.
  Only argon2id fingerprints are stored (like passwords).
- **Log-in:** password first. With 2FA on, the answer is `{"two_factor": true}` and only a
  **half-logged-in cookie** (`crq_2fa`, HttpOnly, SameSite=Strict, 5 minutes). That state opens
  **nothing**: every page redirects to /login, every API call gets 401, the WebSocket is closed (4401).
  Even the half token sent as a session cookie is refused (`accounts.session_user` skips
  `mfa_pending` sessions). After a right code (or a recovery code), a **fresh** session is made.
- **Codes:** standard TOTP (RFC 6238; 6 digits, 30 seconds), works with Google Authenticator,
  Microsoft Authenticator, Authy and others. **±1 time step** is allowed for clock drift.
  **Replay protection:** the newest step used is remembered; that code, or an older one, is refused.
  The check-and-save is one `UPDATE … WHERE`, so two requests with the same code can't both pass.
- **Rate limits:** 5 wrong codes per account in 15 minutes (log-in, setup and switching off), then
  429 with Retry-After, even for the right code. Code tries also count towards the per-computer limit.
- **Switching off** needs the **password + a current code** (or a recovery code).
- **Owner reset (lost phone):** People card → "Reset 2FA" next to a member, or
  `DELETE /api/orgs/current/members/{user_id}/2fa`. Only members of the owner's current organisation
  (others get "member not found"); not your own 2FA (use a recovery code). Audited.
- **Audit log:** `account.2fa_on`, `account.2fa_off`, `account.2fa_recovery_used` (codes left),
  `account.2fa_failed` (where: login / setup / switch off), `member.2fa_reset`, and `account.login`
  now says `two_factor: app | recovery`.
- **Optional per person.** Nobody has 2FA after the upgrade.
- **Migration 0015** (working downgrade): `users.totp_secret`, `totp_pending`, `totp_enabled_at`,
  `totp_last_step`; `user_sessions.mfa_pending` (existing sessions get 0); new table `recovery_codes`.
  The downgrade removes the 2FA data and ends half-logged-in sessions; accounts, members and normal
  sessions stay.
- **New free libraries:** `pyotp` (codes), `segno` (QR code), `cryptography` (encryption), in
  `requirements.txt` and `requirements-lock.txt`.

## Secret storage: encrypted at rest, and the trade-off

A TOTP secret can't be a one-way fingerprint: CRQ must read it again to check codes. So it is
**encrypted** (Fernet = AES-128-CBC + HMAC-SHA256 from `cryptography`) before it goes into the
database; the column holds `fernet1:gAAAA…`, never the secret.

The key is `CRQ_SECRET_KEY`, from the environment or from the `.env` file in the CRQ folder. If there
is none, CRQ **generates a random key and adds it to `.env`** the first time someone sets 2FA up
(file permissions 600: readable by you only). `.env` is in `.gitignore` and is never committed.

Honest limits:
- It protects **copies** of `evergreen.db` (a backup, a copied file). It does not protect against
  someone who has the whole computer, because `.env` sits next to the database. That is normal for a
  local app.
- **Backups (S7-T7) don't contain `.env`.** Keep a copy of `.env` somewhere safe, separately.
- **Losing the key = every authenticator app stops working for CRQ.** People can still log in with a
  **recovery code** (those are argon2 fingerprints, not encrypted), or an owner resets their 2FA; then
  they set 2FA up again. Tested (`test_totp_secret_key_from_env_and_lost_key`).
- Rate-limit counts live in memory (as for passwords, S7-T1): a restart forgets them.
- New recovery codes: switch 2FA off and on again (there is no separate "new codes" button yet).

## Real run (temporary database and temporary .env; requests sent into the app, no port)

```
signup -> 201
setup -> secret shown as text: ZHZT OX3I… ; QR: data:image/svg+xml;charset… (drawn locally)
enable -> 10 recovery codes
password step -> 200 two_factor: True cookies: ['crq_2fa']
dashboard while half logged in -> 401 ; websocket -> {'type': 'websocket.close', 'code': 4401}
wrong code -> 401
right code -> 200 cookies: ['crq_csrf', 'crq_session']
same code again (replay) -> 401
recovery code -> 200
same recovery code again -> 401
stored secret: fernet1:gAAAAABrCvtzYdO9QX3qqE… | plain secret in DB: False
recovery hash: $argon2id$v=19$m=19456,t=2,p=1$X…
  owner@example.in account.2fa_failed {"ip": "127.0.0.1", "where": "login"}
  owner@example.in account.login {"ip": "127.0.0.1", "two_factor": "recovery"}
  owner@example.in account.2fa_recovery_used {"codes_left": 9, "ip": "127.0.0.1"}
  owner@example.in account.2fa_failed {"ip": "127.0.0.1", "where": "login"}
  owner@example.in account.login {"ip": "127.0.0.1", "two_factor": "app"}
  owner@example.in account.2fa_failed {"ip": "127.0.0.1", "where": "login"}
  owner@example.in account.2fa_on {"ip": "127.0.0.1"}
.env afterwards:
  # S7-T9: encrypts 2FA secrets. Keep it safe; losing it means everyone's 2FA must be reset.
  CRQ_SECRET_KEY=<hidden>          (-rw------- : readable by the owner only)
```

## Tests (`tests/test_totp.py`, 13 tests, + 1 migration test, + 1 browser test)

All use a **fixed clock** (`twofactor.clock`) and no network.
- setup: QR is a local SVG, secret is base32, 2FA is off until a right code; wrong code refused;
  10 distinct recovery codes; secret stored encrypted, codes stored as argon2; `.env` key made (600);
- the half-logged-in state is refused by **every** route (50+), the dashboard page and the WebSocket,
  even when its token is sent as a session cookie;
- log-in with password then code; wrong code refused and audited; a code without the password step fails;
- replay: the same code (and an older one) refused; the next step's code works;
- clock drift: ±1 step accepted, ±2 refused;
- recovery code works once (case and spaces don't matter); audited with codes left;
- rate limits at log-in and at setup (429 + Retry-After, even for the right code);
- the half-logged-in step expires;
- switching off needs password + code; afterwards the password alone logs in;
- owner reset: analysts can't, the owner can't reset their own, a member's reset is audited;
- organisation isolation: an owner of another org gets 404 and the member's 2FA stays on;
- lost / changed key: app codes stop working, recovery codes still work;
- migration 0015: existing sessions stay logged in; downgrade removes 2FA data, ends half sessions,
  keeps accounts / members; upgrade again matches the models;
- **browser (Playwright):** Security → turn on → the test computes the code from the secret shown →
  10 recovery codes → log out → password → wrong code shows an error → right code → dashboard.

Guard tests updated: `test_structure` (6 new routes), `test_offline_ui` (`security.js`, no internet
addresses), `test_isolation` (your own 2FA routes are open to viewers, like log-out).
