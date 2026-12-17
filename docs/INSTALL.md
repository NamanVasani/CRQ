# Install CRQ

Two ways. Pick **one**. Both give you CRQ at **http://127.0.0.1:8002** on your own computer only.

| | Docker | Python |
|---|---|---|
| You need | Docker (Docker Desktop, Colima or OrbStack) | Python 3.12 |
| Start | `docker compose up --build` | `.venv/bin/python run.py` |
| Your data | in the Docker volume `crq-data` | in `evergreen.db` in the CRQ folder |
| Good for | "just run it" | changing the code, running the tests |

Port **8002** can be used by only one program. If CRQ is already running one way, stop it (Ctrl+C) before starting
it the other way. If something else uses 8002, CRQ stops with an error instead of picking another port.

## 0. Get the code

The repository is private for now: ask Naman for read access on GitHub first. Then:

```sh
git clone https://github.com/NamanVasani/CRQ.git
cd CRQ
```

## A. With Docker (one command)

1. Install Docker. On a Mac without Docker Desktop: `brew install colima docker docker-compose` then `colima start`.
2. In the CRQ folder:
   ```sh
   docker compose up --build
   ```
   The first time takes about a minute. Wait for `Application startup complete`.
3. Open **http://127.0.0.1:8002** and continue with [First start](#first-start).

Stop: Ctrl+C (or `docker compose down`). Start again: `docker compose up`. Your data stays in the volume.
**Never** run `docker compose down -v` unless you want to delete all CRQ data.
Update to a new version: `git pull` then `docker compose up --build`.

## B. With Python 3.12

macOS / Linux:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -c requirements-lock.txt
.venv/bin/python run.py
```

Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -c requirements-lock.txt
.venv\Scripts\python run.py
```

Open **http://127.0.0.1:8002**. Stop with Ctrl+C. Update: `git pull`, run the `pip install` line again, start again.

## First start

1. CRQ opens the log-in page. The **first account** you create (e-mail + a password of 10+ characters, "Create account")
   becomes the **owner**. After that, sign-up is closed: new people join only with an invite from an owner.
2. CRQ starts with a **made-up example company** (Evergreen Infotech Solutions) so you can look around.
   Replace it with your own assets in *Inventory* (see the [user guide](USER_GUIDE.md)).
3. It downloads public threat data (CISA KEV, FIRST EPSS, NVD) at start and every night. Without internet it uses
   the last saved copy and says how old it is.
4. Recommended: *Security* → set up two-factor log-in (an authenticator app).

## Optional extras

| What | How |
|---|---|
| **Plain-words explanations by a local AI** | Install [Ollama](https://ollama.com), then `ollama pull gemma4:12b-it-qat` (or set `CRQ_AI_MODEL` to a model you have). Without it CRQ uses template sentences. In Docker, CRQ reaches the Ollama on your computer by itself. |
| **Telegram / e-mail alerts** | Fill in the Telegram bot token or Brevo key in `.env` (see `.env.example`), restart, then *Alerts* in CRQ. |
| **Crash reports (Sentry)** | Put `SENTRY_DSN=…` in `.env`, then `python -m app.monitoring --test`. No personal data is sent. |
| **Faster NVD downloads** | Get a free NVD API key (sign up at <https://nvd.nist.gov/developers/request-an-api-key>; NVD e-mails you a link to activate it), put it in `.env` as `NVD_API_KEY=…` and restart CRQ. With the key CRQ asks NVD every 0.6 s (NVD allows 50 requests in 30 s); without it every 6 s (5 in 30 s). The key is sent only to NVD, never logged and never committed. If NVD still says "too many requests", CRQ waits, retries, and loads the rest at the next nightly refresh: *How we calculate* then shows "partial — some weaknesses not loaded yet". |

## Settings (`.env`)

Copy `.env.example` to `.env` and fill in only what you need; restart CRQ after a change. `.env` is never committed
and never put into the Docker image. Everything is optional.

| Setting | Default | What it does |
|---|---|---|
| `DATA_MODE` | `real` | `demo` = a separate demo database with simulated live events |
| `DATABASE_URL` | `sqlite:///evergreen.db` | the real database |
| `DEMO_DATABASE_URL` | `data/demo.db` | the demo database (must differ from the real one) |
| `CRQ_SEED_DEMO` | off | `on` loads the fictional demo company (Evergreen) into an EMPTY database at start; a real install starts empty (R1-B). `DATA_MODE=demo` always loads it |
| `CRQ_SIGNUP` | `closed` | `open` lets anyone create an account (each gets an empty organisation) |
| `CRQ_ALLOWED_HOSTS` | | extra host names CRQ answers to, besides 127.0.0.1 and localhost |
| `CRQ_TRUSTED_PROXIES` | | comma-separated IPs / networks of your reverse proxy (e.g. `127.0.0.1`). Only from these is `X-Forwarded-For` believed, so login limits count each real visitor (also read as `TRUSTED_PROXIES`) |
| `CRQ_COOKIE_SECURE` | | `1` = cookies only over HTTPS (set automatically when reached over HTTPS) |
| `CRQ_SECRET_KEY` | made on first use | encrypts two-factor secrets. **Back it up separately from the database** |
| `CRQ_ENV_FILE` | `.env` | where CRQ reads (and writes `CRQ_SECRET_KEY` into) settings |
| `CRQ_BACKUP_DIR` | `data/crq-backups` | where backups go |
| `FEED_CACHE_DIR` | `data/feeds` | saved copies of the threat data |
| `NVD_API_KEY` | | free NVD key (<https://nvd.nist.gov/developers/request-an-api-key>): requests every 0.6 s instead of 6 s |
| `CRQ_SCHEDULER` | `on` | `off` = no nightly threat-data refresh |
| `CRQ_NVD_QUEUE` | `on` | `off` = new software is not looked up in NVD in the background right after it is added (it then shows "Not checked yet" until the nightly refresh) |
| `CRQ_REFRESH_HOUR` / `CRQ_REFRESH_MINUTE` | `3` / `15` | time of the nightly refresh |
| `CRQ_CATCH_UP_DELAY` | `30` | seconds after start before a missed nightly refresh is caught up (only when the threat data is older than 24 h; CRQ also checks every hour) |
| `CRQ_ML_MODEL` | `show` | `off` / `show` (model's chance next to EPSS) / `lambda` (also used, cautiously, in λ) |
| `CRQ_ML_SCORES` | `ml/models/crq_model_scores.csv.gz` | the model's score file |
| `CRQ_AI` | `on` | `off` = template explanations only |
| `CRQ_AI_MODEL` | `gemma4:12b-it-qat` | the Ollama model |
| `CRQ_OLLAMA_URL` | `http://127.0.0.1:11434` | must be this computer (anything else is refused) |
| `CRQ_AI_TIMEOUT` | `120` | seconds to wait for one AI answer |
| `CRQ_TELEGRAM_BOT_TOKEN` | | Telegram alerts |
| `CRQ_BREVO_API_KEY` / `CRQ_BREVO_SENDER` | | e-mail alerts (Brevo free plan) |
| `CRQ_PUBLIC_URL` | `http://127.0.0.1:8002` | the address put in alert messages |
| `SENTRY_DSN` | | crash reports to Sentry (off when empty) |
| `CRQ_RELEASE` | | a version label for Sentry reports |
| `CRQ_PUBLIC_DEMO` | `off` | the public online demo; needs `DATA_MODE=demo` (see [deploy guide](deploy/ORACLE_DEMO.md)) |
| `CRQ_DEMO_PASSWORD` | `try-the-crq-demo` | the shared demo log-in's password (public demo only) |
| `CRQ_IN_DOCKER` | | set by the Docker image; lets CRQ reach Ollama on your computer |

## Backups

```sh
.venv/bin/python -m app.backup create      # a backup now (the newest 7 are kept)
.venv/bin/python -m app.backup drill       # check the newest backup by restoring it into a copy
```

Owners can also make one from the screen. With Docker, prefix the commands with `docker compose exec crq python -m …`.
Keep your `.env` (it holds `CRQ_SECRET_KEY`) with your backups, but **separately** from them.

## Run the tests (for developers)

```sh
.venv/bin/python -m pip install -r requirements-dev.txt -c requirements-lock.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest -q          # all must pass, none skipped
```

## Something wrong?

| Problem | Fix |
|---|---|
| `address already in use` / port 8002 busy | another CRQ (or program) runs on 8002: stop it |
| page says "unknown host" | open `http://127.0.0.1:8002`, not your computer's network name |
| "Create account" says sign-up is closed | an account exists already: ask an owner for an invite |
| threat data "stale" | no internet at the nightly refresh; it retries, or restart CRQ |
| explanations say "Template text" | Ollama isn't running or the model isn't installed (optional) |
| lost the authenticator app | log in with a recovery code, or an owner resets your 2FA |
