# S7-T1 evidence: accounts (sign up, log in, security)

**Date:** 28 November 2026 · **Branch:** `s7-t1-accounts`

## What was built

- **Accounts** (`app/auth/accounts.py`, migration `0012`): tables `users` and `user_sessions`.
  - Passwords are stored only as an **argon2id fingerprint** (`argon2-cffi`, free, open source;
    64 MiB memory, 3 passes). The password itself is never saved anywhere.
  - A login creates a random session token. The browser keeps it in a cookie; the database keeps
    only its **SHA-256 fingerprint**, so a stolen copy of the database can't be used to log in.
  - Sessions end after 12 hours or at **Log out**.
  - A wrong e-mail and a wrong password get the **same message** and take about the same time, so
    nobody can test which e-mails have an account.
- **Sign-up rule (secure default):** the **first** account of an installation can be created from the
  login page and becomes the owner. After that, sign-up is **closed** (`CRQ_SIGNUP=open` in `.env`
  opens it). More people join through invites (S7-T2).
- **The gate** (`app/auth/middleware.py`) in front of every page, API call and the WebSocket:
  1. Host check (only `127.0.0.1` / `localhost`, more via `CRQ_ALLOWED_HOSTS`): blocks DNS rebinding.
  2. Origin check: changes and the WebSocket must come from CRQ's own page.
  3. Logged-out users: pages → redirect to `/login`; API and `/health` → **401**; WebSocket →
     closed with code **4401**. Public: the login page, log-in / sign-up calls, static files,
     `/health/live` and `/health/ready` (for monitoring later; they show no data).
  4. **CSRF:** every POST / PUT / PATCH / DELETE must carry the session's CSRF token in
     `X-CSRF-Token`. `static/js/auth.js` adds it automatically from the `crq_csrf` cookie.
  5. Security headers: `X-Frame-Options: DENY`, `nosniff`, a strict Content-Security-Policy
     (scripts only from CRQ itself), `Cache-Control: no-store`.
- **Cookies:** `crq_session` is `HttpOnly` + `SameSite=Strict`; `Secure` is added automatically over
  HTTPS (or with `CRQ_COOKIE_SECURE=1`). On plain `http://127.0.0.1` some browsers drop `Secure`
  cookies, so it follows the connection.
- **Rate limits** (`app/auth/ratelimit.py`, in memory): 5 wrong passwords per e-mail per 15 minutes,
  30 log-in tries per computer per 15 minutes, 10 sign-ups per computer per 15 minutes → **429** with
  `Retry-After`. A restart forgets the counts (fine for a local app; written down here).
- **Log-in page** `/login` (`login.html`, `login.js`) and a **Log out** button with the user's e-mail in
  the top bar. No CDN: everything is served by CRQ.
- App still binds to **127.0.0.1:8002** only (`run.py` unchanged).

## Tests (`tests/test_auth.py`, 22 tests, plus 1 browser test and 1 migration test)

Requests go straight into the app object (`tests/asgi_client.py`): no network, no port.

- every API route and page from the app's own route list, logged out → 401 or redirect (44 checked);
- WebSocket logged out → closed (4401); logged in → gets the dashboard;
- password only as `$argon2id$…`; session cookie only as its SHA-256;
- cookie flags (HttpOnly, SameSite=Strict, Secure over HTTPS);
- CSRF missing / wrong → 403; other website (Origin) → 403; unknown Host → 400;
- 6th wrong password → 429 (even with the right password); other e-mails not blocked; per-computer limit;
- expired session → 401 and cleaned up; log-out makes an old copied cookie useless;
- first sign-up allowed, second refused (403) unless `CRQ_SIGNUP=open`;
- log-in and sign-up refuse form posts (login CSRF);
- browser (Playwright, port 0): logs in through the form, sees the e-mail, logs out, is redirected.

The existing browser tests now log in first through the real login page.

## Real run on a temporary database (no port; requests sent into the app)

```
logged out  GET /             -> 303 /login
logged out  GET /api/dashboard -> 401 {'ok': False, 'error': 'log in first'}
logged out  WebSocket /ws     -> [{'type': 'websocket.close', 'code': 4401}]
first sign-up                 -> 201 {'ok': True, 'email': 'owner@example.in'}
cookies set: ['crq_session; HttpOnly; Max-Age=43200; Path=/; SameSite=strict', 'crq_csrf; Max-Age=43200; Path=/; SameSite=strict']
logged in   GET /api/dashboard -> 200 11 assets
PUT without CSRF token        -> 403 {'ok': False, 'error': 'missing or wrong CSRF token; reload the page'}
second sign-up                -> 403 {'ok': False, 'errors': ['sign-up is closed; ask the owner of your organisation for an invite']}
6th wrong password            -> 429 {'ok': False, 'errors': ['too many tries; wait 900 seconds and try again']} Retry-After 900
users row: [(1, 'owner@example.in', '$argon2id$v=19$m=65536,t=3,p=4…')]
```

## Flaky test seen

`test_browser_software_table_needs_a_version_choice` failed **once in 5 runs** while the Mac was busy:
the test clicked "+ Add software" before the asset list had loaded. The test now waits for the list
first (a test timing issue, not an app bug). Passed 3 of 3 runs afterwards.

## Your check (Naman) ⏳ waiting for you

Before updating: `.venv/bin/pip install -r requirements.txt` (adds `argon2-cffi`).

```sh
.venv/bin/python -m pytest -v -k auth
```
Open the dashboard in a private window: you're sent to the login page. The first account you
create becomes the owner.

**Understand it:** why store a password *fingerprint* instead of the password?
(If the database is ever copied or stolen, the attacker gets only fingerprints. argon2 is slow and
memory-hungry on purpose, so guessing passwords from them costs a huge amount of computing time,
and the same password gives a different fingerprint for every user because of the salt.)
