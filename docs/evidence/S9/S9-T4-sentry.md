# S9-T4 evidence: Sentry error reporting (optional, no personal data)

**Date:** 29 November 2026 · **Branch:** `s9-t4-sentry`

## What was built

- **`app/monitoring.py`**: crash reports to Sentry, **off unless `SENTRY_DSN` is set** (in `.env` or the environment;
  `.env.example` has the empty line). Switched on when CRQ starts (`app/main.py`), before the app is built.
  A wrong DSN or a missing package never stops CRQ (it logs one line and carries on without Sentry).
- **Library:** `sentry-sdk` 3.0.1 (free, open source, MIT), added to `requirements.txt` and the lock file.
  It is imported only when `SENTRY_DSN` is set.
- **No personal data, twice:**
  1. the SDK's own switches (`data_collection`) collect nothing about people: no user info, cookies, request
     headers, request bodies, URL query strings, code variables, database values or AI prompts/answers;
  2. `scrub()` runs on every report before it leaves (and `scrub_breadcrumb()` on the trail before it), in case a
     future SDK version changes its defaults: it keeps only the request's method and address (without `?…`),
     removes user, computer name, cookies, bodies, headers (except browser type), variables and extra data, and
     replaces **e-mail addresses** with `[email]` and **IP addresses** (IPv4 and IPv6) with `[ip]` in messages,
     error texts and code lines.
- Errors only: no performance tracing, no session tracking, no client reports. Computer name sent as `crq`.
- **Check command** (for you): `.venv/bin/python -m app.monitoring --test` sends one harmless test error.
- The public demo (`deploy/demo/`) passes `SENTRY_DSN` from `demo.env` (empty = off).

## What a real crash report contains (fake transport, temporary database, nothing sent)

CRQ was started as in real use (`SENTRY_DSN` set before start), a user `owner@example.com` signed up, and the dashboard
was made to crash with the e-mail in the error and in a code variable, called with `X-Forwarded-For: 203.0.113.9`:

```json
{
 "level": "error",
 "environment": "real",
 "server_name": null,
 "request": {"url": "http://[ip]:8002/api/dashboard", "method": "GET"},
 "user": null,
 "contexts": {"trace": {"trace_id": "1caaaaeb…"}, "runtime": {"name": "CPython", "version": "3.12.16"}},
 "exception": [{"type": "RuntimeError", "value": "dashboard failed for [email] 30",
                "last_frames": [{"function": "dashboard_api", "module": "app.api.routes", "vars": "(none)"},
                                {"function": "broken", "vars": "(none)"}]}],
 "breadcrumbs": ["SELECT users.id, users.email, … WHERE users.id = ?", "…"]
}
leaks: []      ← the e-mail, IP, session cookie and the variable's value appear nowhere in the bytes that would be sent
```

(The breadcrumbs are the database queries' **text** with `?` placeholders; their values are removed.)

## Tests: `tests/test_monitoring.py` (10), all with a fake transport and no network

Off without a DSN (nothing initialised; `--test` says "off") · DSN from `.env` · a broken DSN never stops CRQ ·
the SDK's switches · `scrub()` on a report full of personal data (e-mail, IPv4, IPv6, cookie, password, computer name,
variables, query string, extra data) · a real crash in a FastAPI app with cookies, body, query string and
`X-Forwarded-For` · messages, breadcrumbs and error logs · the test command sends exactly one harmless error · wiring ·
**a crash inside CRQ itself, started as in real use, in a fresh process: one report, no leaks.**

## Your part (waiting for Naman)

1. Sign up at **sentry.io** (free "Developer" plan; no card needed). Create a project: platform **FastAPI**, name `crq`.
2. Copy its **DSN** (Settings → Projects → crq → Client Keys). It looks like `https://…@….ingest.sentry.io/…`.
3. Put it in your `.env` on its own line: `SENTRY_DSN=https://…` (never in Git; `.env` is ignored).
4. Install the new library once and send a test error:
   ```sh
   .venv/bin/python -m pip install -r requirements.txt -c requirements-lock.txt
   .venv/bin/python -m app.monitoring --test
   ```
5. In Sentry → **Issues** you see "CRQ Sentry test: if you can read this, error reporting works". Open it and check:
   no e-mail, no IP address, no cookies. Restart CRQ to switch reporting on for the app itself.

**Understand it:** an error report travels to another company's servers. If it carried e-mails, passwords or
customer files, every crash would be a small data leak. So CRQ sends only *what* broke, never *who* was using it.
