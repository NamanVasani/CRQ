"""Shared test setup.

stored_db: a temporary database seeded from assets.json, with risk calculated from fixed
threat-intel values (no internet). The real evergreen.db is never used.
"""
import os

import pytest
from hypothesis import settings
from sqlalchemy import create_engine, pool

import app.api.assessments as assessments_api
import app.api.auth as auth_api
import app.api.live as live_api
import app.api.orgs as orgs_api
import app.api.planner as planner_api
import app.api.exports as exports_api
import app.api.backups as backups_api
import app.api.customer as customer_api
import app.services.audit as audit_service
import app.services.delivery as delivery
import app.ai.ollama as ollama
import app.auth.middleware as auth_middleware
import app.auth.ratelimit as ratelimit
import app.api.findings as findings_api
import app.api.inventory as inventory_api
import app.api.risk as risk_api
import app.db.seed as seed_module
import app.demo.simulation as simulation
import app.services.assessment as assessment
import app.intel.adapters as adapters
import app.services.health as health
from app.db.seed import seed_assets
from app.state import demo_overlay

# Monte Carlo runs take a few milliseconds each and vary with machine load, so Hypothesis's
# per-example time limit (deadline) is switched off to avoid false failures.
# "crq" (default) tries 100 random inputs per rule; "thorough" tries 1,000:
#   HYPOTHESIS_PROFILE=thorough .venv/bin/python -m pytest tests/test_risk_properties.py
settings.register_profile("crq", deadline=None)
settings.register_profile("thorough", deadline=None, max_examples=1000)
settings.load_profile(os.getenv("HYPOTHESIS_PROFILE", "crq"))


@pytest.fixture(autouse=True)
def no_internet_and_temp_feed_cache(tmp_path, monkeypatch):
    """Every test: feed downloads fail at once (no internet, S3-T1), waits are skipped, and the
    feed cache lives in a temporary folder, never in data/."""
    def offline(*args, **kwargs):
        raise adapters.urllib.error.URLError("no internet in tests")
    monkeypatch.setattr(adapters, "urlopen", offline)
    monkeypatch.setattr(adapters, "sleep", lambda seconds: None)
    monkeypatch.setattr(adapters, "CACHE_DIR", tmp_path / "feed-cache")
    monkeypatch.setattr(adapters, "_nvd_last", [float("-inf")])   # no test waits for the NVD question of another test
    monkeypatch.setattr(adapters, "_half", {})
    monkeypatch.setenv("CRQ_SCHEDULER", "off")   # no daily timer inside tests (S3-T2)
    monkeypatch.setenv("CRQ_NVD_QUEUE", "off")   # R1-A: no background NVD thread; tests call lookup.run_queue themselves
    import app.intel.lookup as lookup
    monkeypatch.setattr(lookup, "state", {})
    # S6-T7: tests never read a locally built model score list; test_mlscore.py writes its own.
    monkeypatch.setenv("CRQ_ML_SCORES", str(tmp_path / "no-crq-model-scores.csv.gz"))
    monkeypatch.delenv("CRQ_ML_MODEL", raising=False)
    # S7-T1: sign-up rules and cookie settings come from .env in real use; tests start from the defaults.
    for name in ("CRQ_SIGNUP", "CRQ_COOKIE_SECURE", "CRQ_ALLOWED_HOSTS", "CRQ_TRUSTED_PROXIES", "TRUSTED_PROXIES"):
        monkeypatch.delenv(name, raising=False)
    ratelimit.reset_all()
    # S7-T9: the 2FA encryption key never comes from (or goes into) the real .env.
    monkeypatch.delenv("CRQ_SECRET_KEY", raising=False)
    monkeypatch.setenv("CRQ_ENV_FILE", str(tmp_path / "test.env"))
    monkeypatch.setenv("CRQ_BACKUP_DIR", str(tmp_path / "crq-backups"))   # S7-T7: never data/ or backups/
    # S8-T2: Telegram and Brevo are never reached from tests, and their keys never come from the real .env.
    monkeypatch.setattr(delivery, "urlopen", offline)
    for name in ("CRQ_TELEGRAM_BOT_TOKEN", "CRQ_BREVO_API_KEY", "CRQ_BREVO_SENDER", "CRQ_PUBLIC_URL"):
        monkeypatch.delenv(name, raising=False)
    # S8-T3: tests never reach a real AI model (Ollama may be running on this computer); they replace it.
    monkeypatch.setattr(ollama, "urlopen", offline)
    # CERT-In: never the real site in tests; tests that need pages pass saved copies (tests/fixtures/certin).
    from app.intel import certin
    monkeypatch.setattr(certin, "urlopen", offline)
    monkeypatch.setattr(certin, "sleep", lambda seconds: None)
    certin._notes_memo.clear()
    for name in ("CRQ_AI", "CRQ_AI_MODEL", "CRQ_OLLAMA_URL", "CRQ_AI_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)


def fixed_intel(cve_ids, known=()):
    """Stand-in for the internet feeds: every CVE gets EPSS 0.20, CVSS 7.5 (v3.1) and is not in KEV."""
    return {cve: 0.2 for cve in cve_ids}, {}, {cve: (7.5, "3.1") for cve in cve_ids}, {}


def temporary_db(tmp_path, monkeypatch, demo):
    """A temporary database used by every module that talks to the database; demo=True loads the fictional company."""
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", poolclass=pool.NullPool)
    for module in (seed_module, assessment, simulation, health, inventory_api, findings_api, risk_api, assessments_api,
                   auth_api, auth_middleware, orgs_api, live_api, planner_api, exports_api, backups_api, audit_service, customer_api):
        monkeypatch.setattr(module, "engine", engine)
    monkeypatch.setattr(assessment, "collect_live_intel", fixed_intel)
    # Start with no demo values and put the shared overlay back afterwards.
    monkeypatch.setitem(demo_overlay, "assets", {})
    monkeypatch.setitem(demo_overlay, "intel", {})
    seed_assets(demo=demo)   # R1-B: the fictional company is loaded only on request
    assert assessment.refresh_risk() == []
    return engine


@pytest.fixture
def stored_db(tmp_path, monkeypatch):
    """A temporary database seeded from assets.json with risk calculated from fixed intel."""
    engine = temporary_db(tmp_path, monkeypatch, demo=True)
    yield engine
    engine.dispose()


@pytest.fixture
def empty_db(tmp_path, monkeypatch):
    """R1-B: a temporary database as a real first install has it: migrations only, no demo company."""
    engine = temporary_db(tmp_path, monkeypatch, demo=False)
    yield engine
    engine.dispose()


def register_downloads(engine, scores=True):
    """As after the first downloads: every product in use has its own full list loaded (possibly an empty one), and every
    stored problem has its attack score. Without this CRQ rightly says "could not be checked yet" everywhere."""
    from sqlalchemy import update
    from sqlalchemy.orm import Session
    from app.db.models import CVEIntel
    from app.intel import lookup, ranges
    with Session(engine) as db:
        for cpe in lookup.wanted_cpes(db):
            ranges.mark_complete(db, cpe)
        if scores:
            db.execute(update(CVEIntel).values(epss_at="2026-12-31T00:00:00+00:00"))
        db.commit()


@pytest.fixture
def checked_db(stored_db):
    """stored_db after every download has finished."""
    register_downloads(stored_db)
    return stored_db


@pytest.fixture
def scenarios_counted(monkeypatch):
    """Tests of the generic scenarios themselves: count them as if the owner had answered the business questions."""
    import app.risk.scenarios as scenario_model
    import app.services.assessment as assessment
    monkeypatch.setattr(scenario_model, "counted", lambda db, org_id: True)
    monkeypatch.setattr(assessment, "counted", lambda db, org_id: True)
