"""S9-T3: the public online demo. Demo data only (never real data), a shared demo log-in, risky changes
switched off, and a nightly reset that can only ever delete the demo database."""
import os
import subprocess
import sys

import pytest
import yaml
from sqlalchemy import create_engine, func, pool, select
from sqlalchemy.orm import Session

import app.db.seed as seed_module
from app.auth import accounts
from app.config import ROOT, check_public_demo
from app.db.models import Asset, Membership, User
from app.demo import public, reset
from app.main import app
from tests.asgi_client import Client

DEMO = ROOT / "deploy" / "demo"


@pytest.fixture
def public_on(monkeypatch):
    monkeypatch.setenv("CRQ_PUBLIC_DEMO", "on")
    monkeypatch.delenv("CRQ_DEMO_PASSWORD", raising=False)


@pytest.fixture
def demo_logged_in(stored_db, public_on):
    public.ensure_accounts(stored_db)
    client = Client(app)
    answer = client.post("/api/auth/login", json={"email": public.DEMO_EMAIL, "password": public.DEFAULT_PASSWORD})
    assert answer.status == 200
    return client


def test_public_demo_refuses_real_data():
    check_public_demo("demo", True)
    check_public_demo("real", False)
    with pytest.raises(ValueError, match="never uses real data"):
        check_public_demo("real", True)


def test_public_demo_refuses_to_start_on_real_data_in_a_fresh_process(tmp_path):
    env = {**os.environ, "CRQ_PUBLIC_DEMO": "on", "DATA_MODE": "real", "DATABASE_URL": f"sqlite:///{tmp_path / 'x.db'}",
           "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-c", "import app.config"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert done.returncode != 0 and "never uses real data" in done.stderr
    assert not (tmp_path / "x.db").exists()


def test_public_demo_shared_login_is_an_analyst_of_the_fictional_company(stored_db, public_on):
    public.ensure_accounts(stored_db)
    public.ensure_accounts(stored_db)   # safe to run again
    with Session(stored_db) as db:
        visitor = db.scalar(select(User).where(User.email == public.DEMO_EMAIL))
        owner = db.scalar(select(User).where(User.email == public.OWNER_EMAIL))
        roles = {(m.user_id, m.org_id): m.role for m in db.scalars(select(Membership))}
        assert roles == {(owner.id, 1): "owner", (visitor.id, 1): "analyst"}
        assert accounts.authenticate(db, public.DEMO_EMAIL, public.DEFAULT_PASSWORD) is not None
        assert db.scalar(select(func.count()).select_from(User)) == 2


def test_public_demo_login_page_shows_the_demo_login_only_in_the_public_demo(stored_db, monkeypatch):
    client = Client(app)
    assert "demo_login" not in client.get("/api/auth/status").json()
    monkeypatch.setenv("CRQ_PUBLIC_DEMO", "on")
    monkeypatch.setenv("CRQ_DEMO_PASSWORD", "another-demo-pass")
    status = client.get("/api/auth/status").json()
    assert status == {"signup_open": False, "demo_login": {"email": public.DEMO_EMAIL, "password": "another-demo-pass"}}
    monkeypatch.setenv("CRQ_DEMO_PASSWORD", "short")   # too short: the default is used
    assert client.get("/api/auth/status").json()["demo_login"]["password"] == public.DEFAULT_PASSWORD
    script = (ROOT / "app" / "web" / "static" / "js" / "login.js").read_text()
    assert "status.demo_login" in script and "textContent" in script and "innerHTML" not in script


@pytest.mark.parametrize("method, path", [
    ("POST", "/api/auth/signup"), ("POST", "/api/auth/2fa/setup"), ("POST", "/api/auth/2fa/enable"),
    ("PUT", "/api/alerts/channels/email"), ("POST", "/api/alerts/channels/telegram/link"),
    ("POST", "/api/alerts/channels/email/test"), ("DELETE", "/api/alerts/channels/email"),
    ("POST", "/api/backups"), ("POST", "/api/backups/drill"), ("POST", "/api/orgs"),
    ("POST", "/api/orgs/current/invites"), ("DELETE", "/api/orgs/current/invites/1"),
    ("PUT", "/api/orgs/current/members/1"), ("POST", "/api/invites/accept"),
])
def test_public_demo_switches_off_risky_changes(demo_logged_in, method, path):
    answer = demo_logged_in.request(method, path, json={})
    assert answer.status == 403 and "switched off in the public demo" in answer.json()["error"]


def test_public_demo_visitors_can_still_look_and_play(demo_logged_in):
    assert demo_logged_in.get("/api/dashboard").status == 200
    assert demo_logged_in.get("/api/findings").status == 200
    assert demo_logged_in.get("/api/alerts/channels").status == 200          # reading is fine
    assert demo_logged_in.post("/api/ai/explain", json={"asset_id": "EIS-WEB-01", "cve_id": "CVE-2021-44228"}).status == 200
    assert demo_logged_in.post("/api/auth/logout", json={}).status == 200


def test_public_demo_off_changes_nothing(stored_db, monkeypatch):
    monkeypatch.delenv("CRQ_PUBLIC_DEMO", raising=False)
    for method, path in (("POST", "/api/auth/signup"), ("POST", "/api/backups"), ("POST", "/api/orgs")):
        assert public.blocked(method, path) is not None   # the rule exists …
    client = Client(app)
    answer = client.post("/api/auth/signup", json={"email": "first@example.com", "password": "long-enough-pw"})
    assert answer.status == 201                          # … but only applies in the public demo
    assert public.blocked("GET", "/api/backups") is None and public.blocked("POST", "/api/inventory/assets") is None


def test_public_demo_reset_makes_the_demo_database_fresh(tmp_path, monkeypatch, public_on):
    engine = create_engine(f"sqlite:///{tmp_path / 'demo.db'}", poolclass=pool.NullPool)
    monkeypatch.setattr(seed_module, "engine", engine)
    real = f"sqlite:///{tmp_path / 'evergreen.db'}"
    reset.reset(engine, real, "demo")
    with Session(engine) as db:   # a visitor deletes assets and adds an account …
        db.execute(Asset.__table__.delete())
        db.add(User(email="visitor-made@example.com", password_hash="x", created_at="2026-11-29"))
        db.commit()
    reset.reset(engine, real, "demo")
    with Session(engine) as db:   # … and the next morning everything is back
        assert db.scalar(select(func.count()).select_from(Asset)) == 11
        assert sorted(db.scalars(select(User.email))) == [public.DEMO_EMAIL, public.OWNER_EMAIL]
    assert not (tmp_path / "evergreen.db").exists()
    engine.dispose()


def test_public_demo_reset_never_touches_real_data(tmp_path):
    real = f"sqlite:///{tmp_path / 'evergreen.db'}"
    (tmp_path / "evergreen.db").write_bytes(b"real data")
    with pytest.raises(ValueError, match="DATA_MODE is not demo"):
        reset.demo_file(f"sqlite:///{tmp_path / 'demo.db'}", real, "real")
    with pytest.raises(ValueError, match="real database"):
        reset.demo_file(real, real, "demo")
    with pytest.raises(ValueError, match="real database"):
        reset.demo_file(f"sqlite:///{tmp_path / 'other' / 'evergreen.db'}", real, "demo")
    with pytest.raises(ValueError, match="SQLite"):
        reset.demo_file("sqlite://", real, "demo")
    engine = create_engine(real, poolclass=pool.NullPool)
    with pytest.raises(ValueError):
        reset.reset(engine, real, "demo")
    assert (tmp_path / "evergreen.db").read_bytes() == b"real data"


def test_public_demo_reset_command_refuses_outside_demo_mode(tmp_path):
    env = {**os.environ, "DATA_MODE": "real", "DATABASE_URL": f"sqlite:///{tmp_path / 'evergreen.db'}",
           "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("CRQ_PUBLIC_DEMO", None)
    done = subprocess.run([sys.executable, "-m", "app.demo.reset"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert done.returncode == 2 and "DATA_MODE is not demo" in done.stderr
    assert not (tmp_path / "evergreen.db").exists()


def test_public_demo_server_files():
    compose = yaml.safe_load((DEMO / "docker-compose.yml").read_text())
    crq, caddy = compose["services"]["crq"], compose["services"]["caddy"]
    assert "ports" not in crq                                   # only Caddy faces the internet
    assert caddy["ports"] == ["80:80", "443:443"]
    env = crq["environment"]
    assert env["DATA_MODE"] == "demo" and env["CRQ_PUBLIC_DEMO"] == "on" and env["CRQ_AI"] == "off"
    assert env["DEMO_DATABASE_URL"] != env["DATABASE_URL"] and env["CRQ_COOKIE_SECURE"] == "1"
    assert "env_file" not in crq                                # a real .env never reaches the demo
    assert crq["read_only"] is True and crq["cap_drop"] == ["ALL"]
    caddyfile = (DEMO / "Caddyfile").read_text()
    assert "reverse_proxy crq:8002" in caddyfile and "remote_ip delete" in caddyfile
    script = (DEMO / "reset-demo.sh").read_text()
    assert "python -m app.demo.reset" in script and "set -eu" in script and os.access(DEMO / "reset-demo.sh", os.X_OK)
    assert "demo.env" in (ROOT / ".gitignore").read_text() and "**/demo.env" in (ROOT / ".dockerignore").read_text()
    assert "SENTRY_DSN=\n" in (DEMO / "demo.env.example").read_text()   # no real key in the example
    guide = (ROOT / "docs" / "deploy" / "ORACLE_DEMO.md").read_text()
    for must in ("Always Free", "DuckDNS", "reset-demo.sh", "crontab", "443", "deploy key"):
        assert must in guide, must
