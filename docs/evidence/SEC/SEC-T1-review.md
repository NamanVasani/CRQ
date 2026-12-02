# SEC-T1: security review of CRQ

**Date:** 2 December 2026 · **Method:** read every route, the gate (middleware), log-in, 2FA, orgs, backups, outgoing
calls, the browser code, Docker and CI, like an attacker would; `pip-audit` (free) on `requirements-lock.txt` and
`requirements-dev.txt`. **No critical or high problems found.** Every medium is fixed with a regression test.

## Findings

| # | Severity | Problem (proof) | Fix | PR · test |
|---|---|---|---|---|
| M1 | medium | No size limit on request bodies, even on the public log-in / sign-up: one huge request fills the server's memory | the gate refuses bodies over 2 MB **before** the log-in check (Content-Length, or counted while reading) | #83 · `test_sec_huge_*`, `test_sec_chunked_*` |
| M2 | medium | An owner of org B could switch off 2FA of someone who is also in org A (e.g. A's owner who joined B) | only when the caller owns **every** org that person belongs to | #83 · `test_sec_owner_of_another_org_cannot_*` |
| M3 | medium | No way to change a password, so a leaked password could not be replaced | `POST /api/auth/password` {current, new}: current one required, rate limited, **all sessions end**, audit-logged, off in the public demo | #83 · `test_sec_change_password_*` |
| M4 | medium | Backups (every org's data, password fingerprints) were readable by every user of the computer (0644) | backup files and manifests 0600, folder 0700 | #83 · `test_sec_backups_*` |
| M5 | medium | CSP allowed `'unsafe-inline'` styles (CSS injection room) | `style-src 'self'`; a real browser shows zero CSP violations | #84 · `test_sec_csp_*`, `test_sec_dashboard_runs_with_no_csp_violation` |
| L1 | low | No HSTS over HTTPS | sent only over HTTPS | #84 |
| L2 | low | Refusals from the gate (400/401/403/413) had no protective headers | same headers + `default-src 'none'` | #84 |
| L3 | low | CI actions pinned to movable tags (`@v7`) | pinned to exact commits; Dependabot keeps them fresh | this PR · `test_ci_actions_are_pinned_to_exact_commits` |
| L4 | low | `pytest` 8.4.2 (test tool only) has PYSEC-2026-1845 | `pytest>=9.0.3` | this PR |
| L5 | low | `run.py` runs with auto-reload and sends `server: uvicorn` | **not changed** (tests pin `run.py`; reload is used on purpose locally). Docker has neither | — |
| L6 | low | Live `evergreen.db` is 0644 | **Naman:** `chmod 600 evergreen.db` | — |
| L7 | low | Turning 2FA on does not end other sessions | not fixed; changing the password now does | — |
| L8 | low | Rate limits live in memory and reset on restart | known and documented | — |
| L9 | low | Any viewer can ask the local AI to explain (CPU use) | not fixed; answers are cached | — |
| L10 | low | Docker base image pinned by tag, not digest | not fixed | — |
| L11 | low | The `anonymise` command's key file is not formula-guarded | not fixed (your own file, on your computer) | — |
| L12 | note | **No password reset by e-mail** | by design for a local app; an owner can reset a member's 2FA | — |

## Checked and fine

- **Org isolation (IDOR):** all 19 routes with an id and the WebSocket filter by the logged-in org; another org's item gives "not found"; the WebSocket re-checks the session before every push.
- **Log-in:** argon2id, same answer for wrong e-mail/password, rate limits, session tokens stored only as fingerprints, HttpOnly + SameSite=Strict cookies, Secure over HTTPS, fresh session after 2FA, TOTP replay blocked.
- **CSRF:** token header on every change + Origin check + JSON-only log-in.
- **XSS:** the browser code never uses `innerHTML`; names, notes and AI text go in as plain text.
- **SQL injection:** SQLAlchemy queries with parameters only.
- **CSV:** exports put `'` before cells starting with `= + - @` tab or return; import limited to 1 MB / 5,000 rows.
- **SSRF:** Ollama only on this computer; Telegram/Brevo addresses fixed in code; users can't type URLs.
- **Path traversal:** backup names must match `crq-YYYYMMDD-HHMMSS.db`; restore writes a new file only.
- **Errors:** no stack traces to the browser; Sentry off by default and scrubbed.
- **Docker:** non-root, read-only, no capabilities, no-new-privileges, 127.0.0.1 only. **CI:** `contents: read`, `packages: write` only in the Docker job.
- **pip-audit:** `requirements-lock.txt` → no known vulnerabilities.
