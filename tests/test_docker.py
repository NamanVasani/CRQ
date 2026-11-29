"""S9-T1: the Docker packaging keeps CRQ's rules: port 8002 on this computer only, a normal (non-root)
user, the database in a volume, a health check on /health/ready, and no secrets inside the image.
These tests read the files; they don't need Docker installed."""
import re
import runpy
from urllib.error import URLError

import pytest
import yaml

from app.ai import ollama
from app.config import ROOT

DOCKERFILE = (ROOT / "Dockerfile").read_text()
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
IGNORED = {line.strip() for line in (ROOT / ".dockerignore").read_text().splitlines()
           if line.strip() and not line.startswith("#")}
SECRET_WORDS = re.compile(r"(SECRET|TOKEN|PASSWORD|API_KEY|DSN|PRIVATE)", re.I)


def instructions(name):
    return [line.split(None, 1)[1] for line in DOCKERFILE.splitlines() if line.startswith(name + " ")]


def test_docker_base_image_is_pinned_python_312_slim():
    assert instructions("FROM") == ["python:3.12-slim-bookworm"]


def test_docker_runs_as_a_normal_user_that_owns_only_data():
    users = instructions("USER")
    assert users == ["crq"]
    assert DOCKERFILE.index("USER crq") < DOCKERFILE.index("CMD ")
    assert "chown crq:crq /data" in DOCKERFILE and "--chown" not in DOCKERFILE   # code stays root-owned


def test_docker_listens_on_8002_inside_and_compose_publishes_only_on_this_computer():
    cmd = instructions("CMD")[0]
    assert '"--host", "0.0.0.0"' in cmd and '"--port", "8002"' in cmd and "--reload" not in cmd
    assert instructions("EXPOSE") == ["8002"]
    service = COMPOSE["services"]["crq"]
    assert service["ports"] == ["127.0.0.1:8002:8002"]


def test_docker_local_run_py_is_unchanged():
    text = (ROOT / "run.py").read_text()
    assert 'host="127.0.0.1", port=8002, reload=True' in text and "0.0.0.0" not in text


def test_docker_database_and_everything_written_lives_in_the_volume():
    service = COMPOSE["services"]["crq"]
    assert service["volumes"] == ["crq-data:/data"] and "crq-data" in COMPOSE["volumes"]
    env = service["environment"]
    for name in ("DATABASE_URL", "DEMO_DATABASE_URL"):
        assert env[name].startswith("sqlite:////data/")
        assert f"{name}=sqlite:////data/" in DOCKERFILE
    for name in ("CRQ_BACKUP_DIR", "FEED_CACHE_DIR", "CRQ_ENV_FILE"):
        assert env[name].startswith("/data/") and f"{name}=/data/" in DOCKERFILE
    assert 'VOLUME ["/data"]' in DOCKERFILE


def test_docker_compose_is_hardened():
    service = COMPOSE["services"]["crq"]
    assert service["read_only"] is True and service["tmpfs"] == ["/tmp"]
    assert service["cap_drop"] == ["ALL"] and "no-new-privileges:true" in service["security_opt"]


def test_docker_health_check_uses_health_ready():
    assert "HEALTHCHECK" in DOCKERFILE and 'CMD ["python", "docker/healthcheck.py"]' in DOCKERFILE
    check = runpy.run_path(str(ROOT / "docker" / "healthcheck.py"))
    assert check["URL"] == "http://127.0.0.1:8002/health/ready"

    class Answer:
        def __init__(self, status):
            self.status = status

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    seen = []
    assert check["check"](opener=lambda url, timeout: seen.append(url) or Answer(200)) is True
    assert seen == ["http://127.0.0.1:8002/health/ready"]
    assert check["check"](opener=lambda url, timeout: Answer(503)) is False

    def refused(url, timeout):
        raise URLError("connection refused")
    assert check["check"](opener=refused) is False


def test_docker_no_secrets_in_the_image():
    # .env and data never go into the build context …
    for pattern in (".env", ".env.*", "*.db", "backups/", "ml/data/", ".venv", "data/", "*.pem", "*.key", ".git"):
        assert pattern in IGNORED, pattern
    # … nothing copies them in by name, and no secret is set as an image setting.
    assert ".env" not in " ".join(instructions("COPY"))
    assert not instructions("ARG")
    env_lines = re.findall(r"^\s*([A-Z_]+)=", DOCKERFILE, re.M)
    assert env_lines and not [name for name in env_lines if SECRET_WORDS.search(name)]
    compose_env = COMPOSE["services"]["crq"]["environment"]
    assert not [name for name in compose_env if SECRET_WORDS.search(name)]
    assert COMPOSE["services"]["crq"]["env_file"] == [{"path": ".env", "required": False}]   # read at start only


def test_docker_ollama_is_optional_and_only_on_this_computer(monkeypatch):
    monkeypatch.setenv("CRQ_OLLAMA_URL", "http://host.docker.internal:11434")
    monkeypatch.delenv("CRQ_IN_DOCKER", raising=False)
    with pytest.raises(ollama.AIUnavailable):   # outside the container this name isn't "this computer"
        ollama.base_url()
    monkeypatch.setenv("CRQ_IN_DOCKER", "1")
    assert ollama.base_url() == "http://host.docker.internal:11434"
    for other in ("http://ai.example.com:11434", "http://192.0.2.1:11434", "http://host.docker.internal.evil.com:1"):
        monkeypatch.setenv("CRQ_OLLAMA_URL", other)
        with pytest.raises(ollama.AIUnavailable):
            ollama.base_url()
    assert COMPOSE["services"]["crq"]["environment"]["CRQ_OLLAMA_URL"] == "http://host.docker.internal:11434"
    assert "host.docker.internal:host-gateway" in COMPOSE["services"]["crq"]["extra_hosts"]


def test_docker_ollama_absent_means_template_text(monkeypatch):
    monkeypatch.setenv("CRQ_IN_DOCKER", "1")
    monkeypatch.setenv("CRQ_OLLAMA_URL", "http://host.docker.internal:11434")

    def nobody_home(*args, **kwargs):
        raise URLError("connection refused")
    monkeypatch.setattr(ollama, "urlopen", nobody_home)
    with pytest.raises(ollama.AIUnavailable):
        ollama.generate("hi", "be brief")
    assert ollama.status()["reachable"] is False
