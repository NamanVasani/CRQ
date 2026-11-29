# CRQ in a container (S9-T1).
#   Build and start:  docker compose up --build      then open http://127.0.0.1:8002
# Rules kept here:
#   - port 8002 (the app listens on 0.0.0.0 only INSIDE the container; docker-compose.yml publishes it
#     on your computer as 127.0.0.1:8002 only, so other computers on your Wi-Fi can't reach it),
#   - runs as a normal user (no admin power), with the database in the /data volume,
#   - NO secrets inside the image: .env is read when the container starts (see .dockerignore).
# The local way (.venv/bin/python run.py) does not change.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Libraries first (this layer is reused while only CRQ's own code changes). The lock file pins
# exactly the versions CRQ is tested with.
COPY requirements.txt requirements-lock.txt ./
RUN pip install -r requirements.txt -c requirements-lock.txt

# A normal user with no password and no shell; it owns only /data.
RUN useradd --system --uid 10001 --user-group --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin crq \
    && mkdir /data && chown crq:crq /data

# CRQ's code, owned by root and read-only for the app user (a bug can't rewrite the program).
COPY . .

# Everything CRQ writes goes into /data (the volume).
ENV CRQ_IN_DOCKER=1 \
    DATABASE_URL=sqlite:////data/evergreen.db \
    DEMO_DATABASE_URL=sqlite:////data/demo.db \
    CRQ_BACKUP_DIR=/data/backups \
    FEED_CACHE_DIR=/data/feeds \
    CRQ_ENV_FILE=/data/.env \
    CRQ_OLLAMA_URL=http://host.docker.internal:11434

USER crq
VOLUME ["/data"]
EXPOSE 8002

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "docker/healthcheck.py"]

# No --reload in a container. Port 8002 is fixed, like run.py.
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002", "--no-server-header"]
