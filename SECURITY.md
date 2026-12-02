# Security notes

CRQ holds sensitive information about a company's weaknesses, so it is built to keep it on the company's own
computer. This page says what CRQ does, what you must do, and how to report a problem.

## Report a security problem

Please **don't** open a public issue. Write to the project owner privately (GitHub: NamanVasani), with
steps to reproduce. You get an answer within 7 days.

## What CRQ does

| Area | How |
|---|---|
| Where it runs | on `127.0.0.1:8002` only (your computer). In Docker it is published on `127.0.0.1:8002` only, never on your network |
| Log-in | passwords stored only as **argon2id** fingerprints; same answer and time for a wrong e-mail or a wrong password; repeated tries are slowed down |
| Two-factor log-in | authenticator-app codes; secrets **encrypted** in the database with `CRQ_SECRET_KEY`; one-time recovery codes |
| Sessions | random tokens, stored only as fingerprints; cookies HttpOnly, SameSite=Strict, Secure over HTTPS |
| Passwords | change yours with `POST /api/auth/password` (needs the current one); every session then ends |
| Request size | bodies over 2 MB are refused before anything else |
| Forged requests | every change needs a CSRF token and must come from CRQ's own page; unknown host names are refused (DNS-rebinding protection) |
| Browser protections | strict Content-Security-Policy (no inline scripts or styles), no framing, no MIME sniffing, HSTS over HTTPS; the page loads nothing from the internet |
| Organisations | every query is limited to your organisation; roles owner / analyst / viewer are checked on the server |
| Audit log | append-only record of who changed what, and when |
| AI | only a **local** model (Ollama on the same computer); other addresses are refused, so data never goes to an outside AI service. Every number in AI text is checked |
| Error reports | off unless you set `SENTRY_DSN`; then e-mails, IPs, cookies, request bodies and code variables are removed before sending |
| Secrets | only in `.env` (ignored by Git and by Docker); never in the code, the image or the logs |
| Docker | runs as a normal user (not root), read-only program files, no extra Linux capabilities |
| Public demo | refuses to run unless on the separate demo database; risky actions are switched off; reset every night |
| Dependencies | exact versions pinned in `requirements-lock.txt`; checked with `pip-audit`; CI actions pinned to exact commits; Dependabot proposes updates weekly; every change is tested in CI |
| Backups | files readable by you only (0600) |

## What you must do

1. **Keep `.env` safe** and back it up **separately** from the database (it holds `CRQ_SECRET_KEY`).
2. Turn on **two-factor log-in** for every owner.
3. Make **backups** and run the restore **drill** now and then (`python -m app.backup drill`).
4. Don't expose CRQ to the internet directly. If you must, put it behind HTTPS (see `deploy/demo/` for an example
   with Caddy) and set `CRQ_ALLOWED_HOSTS`.
5. Keep CRQ up to date (`git pull`, then reinstall or rebuild).

## Known limits

- No password reset by e-mail (local app). Last review: [SEC-T1](docs/evidence/SEC/SEC-T1-review.md).

- One SQLite database per installation; a backup contains **every** organisation's data.
- The risk numbers are estimates from public data and your own loss guesses (see [docs/methodology.md](docs/methodology.md),
  "Limits and assumptions"). They support decisions; they are not a guarantee.
