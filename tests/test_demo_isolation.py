"""S1-T3: demo events must never change stored data (bug R07).

Every test uses a temporary SQLite file and fixed threat-intel values (no internet).
The real evergreen.db is never used.
"""
import asyncio

import numpy as np
import pytest
from sqlalchemy import create_engine, pool, select
from sqlalchemy.orm import Session

import app.api.live as live
import app.db.seed as seed_module
import app.demo.simulation as simulation
import app.services.assessment as assessment
from app.config import LIVE_SEED, WEB_DIR, resolve_database_url
from app.db.models import Asset, CVEIntel
from app.db.seed import seed_assets
from app.state import demo_overlay

EPSS_EVENT = {"template": 0, "at": 1.0, "factor": 1.2, "detail": 100}  # EPSS jump on CVE-2023-34362
KEV_EVENT = {"template": 1, "at": 2.0, "factor": 1.2, "detail": 100}   # KEV flag on CVE-2021-44228


def fixed_intel(cve_ids):
    """Stand-in for the internet feeds: every CVE gets EPSS 0.20, CVSS 7.5 and is not in KEV."""
    return {cve: 0.2 for cve in cve_ids}, {}, {cve: 7.5 for cve in cve_ids}, []


@pytest.fixture
def stored_db(tmp_path, monkeypatch):
    """A temporary database seeded from assets.json with risk calculated from fixed intel."""
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", poolclass=pool.NullPool)
    for module in (seed_module, assessment, simulation):
        monkeypatch.setattr(module, "engine", engine)
    monkeypatch.setattr(assessment, "collect_live_intel", fixed_intel)
    # Start with no demo values and put the shared overlay back afterwards.
    monkeypatch.setitem(demo_overlay, "assets", {})
    monkeypatch.setitem(demo_overlay, "intel", {})
    seed_assets()
    assert assessment.refresh_risk() == []
    yield engine
    engine.dispose()


def stored_rows(engine):
    """Every column of every stored row, so any change at all is detected."""
    with Session(engine) as db:
        assets = [tuple(getattr(row, c.key) for c in Asset.__table__.columns)
                  for row in db.scalars(select(Asset).order_by(Asset.id))]
        intel = [tuple(getattr(row, c.key) for c in CVEIntel.__table__.columns)
                 for row in db.scalars(select(CVEIntel).order_by(CVEIntel.cve_id))]
    return assets, intel


def run_demo_events(engine):
    """Run a demo session the way the live loop does: reset, two known events, then the seeded timeline."""
    snapshot = simulation.baseline_snapshot()
    simulation.reset_session(snapshot)
    asset_ids = sorted(snapshot["assets"])
    anchors = {asset_id: values["ale"] for asset_id, values in snapshot["assets"].items()}
    multipliers = {asset_id: 1.0 for asset_id in asset_ids}
    simulation.apply_event(EPSS_EVENT, multipliers, anchors, 1)
    simulation.apply_event(KEV_EVENT, multipliers, anchors, 2)
    _, timeline = simulation.build_session_plan(np.random.default_rng(LIVE_SEED), asset_ids)
    event_number = 2
    for item in timeline[:40]:
        if item["kind"] == "drift":
            simulation.apply_drift(item, anchors)
        else:
            event_number += 1
            simulation.apply_event(item, multipliers, anchors, event_number)
    return snapshot


def test_demo_events_never_change_stored_data(stored_db):
    before = stored_rows(stored_db)
    run_demo_events(stored_db)
    assert stored_rows(stored_db) == before


def dashboard_cve(payload, cve_id):
    return next(cve for asset in payload["assets"] for cve in asset["cves"] if cve["cve_id"] == cve_id)


def test_demo_events_still_show_on_the_dashboard(stored_db):
    run_demo_events(stored_db)
    payload = assessment.dashboard_payload()
    assert dashboard_cve(payload, "CVE-2023-34362")["epss"] == pytest.approx(0.271)
    assert dashboard_cve(payload, "CVE-2021-44228")["kev"] is True
    assert len(payload["threats"]) >= 2
    with Session(stored_db) as db:
        assert db.get(CVEIntel, "CVE-2023-34362").epss == 0.2
        assert db.get(CVEIntel, "CVE-2021-44228").kev is False


def test_each_demo_session_starts_from_the_stored_values(stored_db):
    stored = assessment.dashboard_payload()
    snapshot = run_demo_events(stored_db)
    simulation.reset_session(snapshot)
    restarted = assessment.dashboard_payload()
    assert restarted["threats"] == []
    assert restarted["aggregate_ale"] == stored["aggregate_ale"]
    assert dashboard_cve(restarted, "CVE-2023-34362")["epss"] == 0.2


def test_dashboard_reports_the_data_mode(stored_db, monkeypatch):
    monkeypatch.setattr(assessment, "DATA_MODE", "real")
    assert assessment.dashboard_payload()["data_mode"] == "real"
    monkeypatch.setattr(assessment, "DATA_MODE", "demo")
    assert assessment.dashboard_payload()["data_mode"] == "demo"


def run_live_loop(monkeypatch, mode):
    """Run the live loop's start-up with a stub refresh; record whether the demo simulation started."""
    calls = []

    async def no_push():
        calls.append("push")

    async def fake_sessions(snapshot):
        calls.append("demo_sessions")

    monkeypatch.setattr(live, "DATA_MODE", mode)
    monkeypatch.setattr(live, "poll_status", {"state": "starting", "last_poll": None, "errors": []})
    monkeypatch.setattr(live, "refresh_risk", lambda: [])
    monkeypatch.setattr(live, "push_dashboard", no_push)
    monkeypatch.setattr(live, "baseline_snapshot", lambda: {"assets": {}, "intel": {}})
    monkeypatch.setattr(live, "demo_sessions", fake_sessions)
    asyncio.run(asyncio.wait_for(live.live_feed_loop(), timeout=5))
    return calls


def test_real_mode_never_runs_the_demo_simulation(monkeypatch):
    assert run_live_loop(monkeypatch, "real") == ["push"]


def test_demo_mode_runs_the_demo_simulation(monkeypatch):
    assert run_live_loop(monkeypatch, "demo") == ["push", "demo_sessions"]


def test_data_mode_picks_the_database(tmp_path):
    real, demo = f"sqlite:///{tmp_path / 'real.db'}", f"sqlite:///{tmp_path / 'demo.db'}"
    assert resolve_database_url("real", real, demo) == real
    assert resolve_database_url("demo", real, demo) == demo


def test_demo_mode_refuses_the_real_database(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    real = "sqlite:///evergreen.db"
    with pytest.raises(ValueError, match="different database"):
        resolve_database_url("demo", real, real)
    with pytest.raises(ValueError, match="different database"):
        resolve_database_url("demo", real, f"sqlite:///{tmp_path / 'evergreen.db'}")  # same file, other spelling


def test_unknown_data_mode_is_refused():
    with pytest.raises(ValueError, match="DATA_MODE"):
        resolve_database_url("live", "sqlite:///a.db", "sqlite:///b.db")


def test_dashboard_page_has_a_demo_label():
    page = (WEB_DIR / "index.html").read_text()
    assert 'id="demo-badge" hidden' in page
    assert "DEMO DATA" in page
    assert "data.data_mode !== 'demo'" in page
