# S9-T1 evidence: Dockerfile and docker-compose

**Date:** 29 November 2026 · **Branch:** `s9-t1-docker`

## What was built

- **`Dockerfile`**: Python 3.12 slim; libraries installed with the exact tested versions (`requirements-lock.txt`);
  CRQ's code owned by root (read-only for the app); runs as the normal user **`crq`** (uid 10001), which owns only `/data`.
  Inside the container the app listens on `0.0.0.0:8002` (that is only "inside the box"). No `--reload`.
- **`docker-compose.yml`**: publishes **`127.0.0.1:8002` only** (your Mac, never your Wi-Fi), the volume **`crq-data` → `/data`**
  (database, backups, downloaded threat data), `.env` read **at start** (optional; never in the image), and extra
  hardening: read-only program files, no Linux "capabilities", no privilege gain, restart unless stopped.
- **Health check**: `docker/healthcheck.py` asks `/health/ready` every 30 s; 200 = healthy, anything else = unhealthy.
- **`.dockerignore`**: `.env`, `*.db`, `backups/`, `data/`, `ml/data/`, `.venv`, keys, `.git`, tests and docs never enter the image.
- **Optional local AI**: inside the container (`CRQ_IN_DOCKER=1`) Ollama may also be reached as `host.docker.internal`
  (= the computer the container runs on). Every other address is still refused. Not running → template text.
- **Local way unchanged**: `.venv/bin/python run.py` still listens on `127.0.0.1:8002` with auto-reload (guard test unchanged).

## Real run (Docker via Colima on the Mac, arm64), WITHOUT using host port 8002

Your live CRQ was using port 8002, so the test container published **no** port (compose file + an override
`ports: !reset []`) and was checked from inside with `docker exec`.

```
docker build -t crq:s9test .                 → built in 51 s, 92 MB content (426 MB on disk)
health=healthy                               (Docker's own health check, /health/ready)
docker port crq-s9test                       → (nothing: no host port published)
id                                           → uid=10001(crq) gid=999(crq)
/health/ready                                → {"status":"ready","database":"ok","schema":"current"}
ls /data                                     → evergreen.db, feeds/   (owned by crq)
touch /app/x                                 → Read-only file system
find / -name "*.db" -o -name ".env" (image)  → nothing
lsof port 8002 on the Mac                    → still only your own Python (run.py)
```

Sign-up → log-in → dashboard → "In plain words", inside the container:

| Check | Result |
|---|---|
| sign-up (first account) | 201 |
| log-in | 200 |
| dashboard | 200, 11 assets (the fictional Evergreen company) |
| explanation, Ollama on the Mac reachable via `host.docker.internal` | 200, **source = ai** (gemma4:12b-it-qat) |
| explanation, Ollama absent (second container pointed at a closed port) | 200, **source = template**, "Connection refused" |
| Ollama set to `evil.example` / `192.0.2.1` | refused: "not local" (never contacted) |
| restart (`compose down` + `up`, volume kept) | account still there (`signup_open: false`) |

The test containers and volumes were removed afterwards.

## Tests

`tests/test_docker.py` (10): pinned base image, non-root user, 0.0.0.0:8002 inside / `127.0.0.1:8002` outside, `run.py`
unchanged, everything written goes to `/data`, hardening, health check (200 / 503 / refused), no secrets in the image or
compose settings, `host.docker.internal` allowed only inside the container, Ollama absent → AI unavailable (template).

## Your check (waiting for Naman)

Port 8002 can be used by only one program, so **first stop your normal CRQ** (Ctrl+C in its terminal). Then, in the CRQ folder:

```sh
colima start                 # starts Docker (it is installed on your Mac)
docker compose up --build    # first time ~1 minute; then open http://127.0.0.1:8002
```

It starts with an **empty** database in the volume (your `evergreen.db` is not used or touched). Stop with Ctrl+C.

**Understand it:** the container is thrown away and rebuilt for every new version; the volume is a folder outside
the box, so the database survives that.
