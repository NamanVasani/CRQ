"""RISK-T3: company-wide turnover cap, scenarios at most once a year, demo-loss reset script
(docs/evidence/RISK/RISK-T3-company-cap.md).

1. Band known: every simulated year's TOTAL loss (assets + scenarios) is at most 100% of the band's turnover.
2. Scenarios (phishing, ransomware, ...): at most one incident a year, chance 1 - e^-λ, each incident cut at
   the per-incident turnover cap (50%), like assets.
3. scripts/reset_demo_losses.py: dry run by default, --apply writes a backup first, idempotent.
"""
import json
import math
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

import app.api.customer as customer_api
import app.services.assessment as assessment
from app.customer import profile
from app.risk import planner, snapshot
from app.risk.engine import cap_years, company_summary
from app.risk.lambda_rule import annual_probability
from app.risk.scenarios import SCENARIOS, scenario_inputs, scenario_results, simulate_scenario
from tests.fake_request import ANALYST, VIEWER

ROOT = Path(__file__).resolve().parent.parent
NO_SCENARIOS = {key: {"lambda": 0.0} for key in SCENARIOS}


def body(response):
    return response if isinstance(response, dict) else json.loads(response.body)


# ---------- 1. the company-wide cap ----------
def test_company_cap_is_one_year_of_turnover():
    assert profile.COMPANY_CAP_SHARE == 1.0
    for band, (_, turnover) in profile.TURNOVER_BANDS.items():
        assert profile.company_cap(band) == turnover
        assert profile.company_cap(band) >= profile.loss_cap(band)   # one incident never allowed more than a whole year
    assert profile.company_cap(None) is None and profile.company_cap("nope") is None


@settings(max_examples=150, deadline=None)
@given(st.lists(st.lists(st.floats(0, 1e10), min_size=50, max_size=50), min_size=1, max_size=6),
       st.floats(0, 1e10))
def test_company_cap_is_never_exceeded_and_only_lowers(years, cap):
    data = [np.array(row) for row in years]
    result = company_summary(data, cap)
    total = np.sum(data, axis=0)
    capped, share = cap_years(total, cap)
    assert capped.max() <= cap + 1e-6
    assert (capped <= total + 1e-6).all()
    assert result["ale"] <= result["uncapped_ale"] + 0.01
    assert 0 <= share <= 1 and share == float(np.mean(total > cap))
    assert result["p25"] <= result["p50"] <= result["p75"] <= result["p95"] <= cap + 0.01


@settings(max_examples=100, deadline=None)
@given(st.lists(st.floats(0, 1e9), min_size=20, max_size=20), st.floats(0, 1e9), st.floats(0, 1e9))
def test_company_cap_is_monotonic(years, a, b):
    small, big = sorted((a, b))
    low, high = company_summary([np.array(years)], small), company_summary([np.array(years)], big)
    assert low["ale"] <= high["ale"] + 0.01 and low["capped_share"] >= high["capped_share"]


def test_no_band_no_cap():
    years = np.array([1e9, 2e9, 0.0])
    result = company_summary([years], None)
    assert result["company_cap"] is None and result["capped_share"] == 0 and result["ale"] == result["uncapped_ale"]
    assert "turnover" in profile.company_note(None, 0)
    assert profile.company_note("5cr_50cr", 0) is None
    note = profile.company_note("5cr_50cr", 0.012)
    assert "1.2%" in note and "₹20 crore" in note


# ---------- 2. scenarios: at most once a year, per-incident cap ----------
@settings(max_examples=100, deadline=None)
@given(st.floats(0, 365), st.floats(0, 365))
def test_scenario_yearly_chance_is_a_probability_and_monotonic(a, b):
    small, big = sorted((a, b))
    assert 0 <= annual_probability(small) <= annual_probability(big) <= 1


@settings(max_examples=60, deadline=None)
@given(st.floats(0, 50), st.floats(0, 1e8), st.floats(0, 1e8), st.floats(0, 1e8), st.floats(0, 1e8))
def test_scenario_at_most_one_capped_incident_a_year(lam, a, b, c, cap):
    low, likely, high = sorted((a, b, c))
    inputs = scenario_inputs("ransomware", {"lambda": lam, "loss_low": low, "loss_likely": likely, "loss_high": high})
    _, _, free = simulate_scenario("ransomware", inputs, iterations=400)
    _, _, capped = simulate_scenario("ransomware", inputs, iterations=400, loss_cap=cap)
    assert (free <= high * (1 + 1e-9) + 1e-6).all()      # one incident at most: never above one high loss
    assert (capped <= cap + 1e-6).all() and (capped <= free + 1e-6).all()


def test_planner_scenarios_monotonic_in_lambda():
    u = np.random.default_rng(1).random(5000)
    for small, big in ((0.1, 0.2), (0.6, 3.0), (0, 1)):
        assert (planner.breach_counts(u, small) <= planner.breach_counts(u, big)).all()
    assert planner.breach_counts(u, 50).max() == 1


def test_scenario_results_record_cap_and_chance():
    result = scenario_results(loss_cap=1_00_000)
    assert result["loss_cap"] == 1_00_000
    for item in result["items"]:
        assert math.isclose(item["probability"], -math.expm1(-item["lambda"]), abs_tol=1e-4)
        assert item["p95"] <= 1_00_000 + 1e-6


# ---------- snapshot, planner and the dashboard all apply the company cap ----------
def big_inputs(band):
    assets = [{"id": f"A{i}", "name": f"A{i}", "criticality_tier": "critical", "internet_facing": True,
               "loss_low_inr": 1e8, "loss_likely_inr": 4e8, "loss_high_inr": 9e8, "lambda_override": None,
               "lambda_override_reason": None, "cves": {"CVE-1": "affected"}} for i in range(4)]
    return {"assets": assets, "intel": {"CVE-1": {"epss": 0.9, "cvss": 9.8, "kev": True}}, "scenarios": {},
            "controls": {}, "profile": {"turnover_band": band}}


def test_snapshot_and_planner_never_pass_the_company_cap():
    inputs = big_inputs("1_5cr_5cr")   # 4 assets × ₹1.5 crore per-incident cap, + scenarios; company cap ₹3 crore
    cap = profile.company_cap("1_5cr_5cr")
    total = snapshot.run(inputs, iterations=10_000)["total"]
    assert total["p95"] <= cap and total["ale"] <= cap and total["company_cap"] == cap
    assert total["capped_share"] > 0 and total["ale"] < total["uncapped_ale"]
    plan = planner.simulate(inputs, planner.Draws(iterations=10_000))
    assert plan["total"] <= cap and plan["p95"] <= cap
    assert "company_cap" not in snapshot.run(big_inputs(None), iterations=10_000)["total"]   # no band: no cap


def test_dashboard_company_total_and_nudge(stored_db):
    data = body(customer_api.dashboard_summary(VIEWER))   # org 1 has no band in the test data
    assert data["set_turnover"] and data["company_cap"] is None and "turnover" in data["cap_note"]
    assert data["expected_loss"] == round(data["parts"]["software_weaknesses"] + data["parts"]["other_risks"], 2)
    assert data["likely_range"]["low"] <= data["likely_range"]["high"] <= data["bad_year"]["amount"]
    assert "1 in 20" in data["bad_year"]["words"]
    body(customer_api.set_profile(ANALYST, {"turnover_band": "under_40l"}))   # cap ₹25 lakh a year
    capped = body(customer_api.dashboard_summary(VIEWER))
    cap = profile.company_cap("under_40l")
    assert not capped["set_turnover"] and capped["company_cap"] == cap
    assert capped["expected_loss"] <= cap and capped["bad_year"]["amount"] <= cap
    total = assessment.dashboard_payload(1)["company_total"]
    assert total["p95"] <= cap and total["ale"] <= total["uncapped_ale"]
    if total["capped_share"]:
        assert "a business cannot lose more" in capped["cap_note"]


# ---------- 3. the demo-loss reset script (on a COPY only) ----------
SCRIPT = ROOT / "scripts" / "reset_demo_losses.py"


def run_script(db_path, *args):
    return subprocess.run([sys.executable, str(SCRIPT), "--db", str(db_path), *args], capture_output=True, text=True,
                          cwd=ROOT, timeout=120)


def test_reset_script_dry_run_apply_backup_idempotent(stored_db, tmp_path):
    source = Path(stored_db.url.database)
    copy = tmp_path / "copy.db"
    shutil.copy(source, copy)

    def rows():
        with sqlite3.connect(copy) as con:
            return con.execute("SELECT id, loss_low_inr, loss_likely_inr, loss_high_inr FROM assets WHERE org_id = 1 "
                               "ORDER BY id").fetchall()

    before = rows()
    dry = run_script(copy)
    assert dry.returncode == 0, dry.stderr
    assert "DRY RUN" in dry.stdout and rows() == before and not list(tmp_path.glob("copy.db.before-reset-*"))
    applied = run_script(copy, "--apply")
    assert applied.returncode == 0, applied.stderr
    backups = list(tmp_path.glob("copy.db.before-reset-*"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as con:   # the backup is the untouched database
        assert con.execute("SELECT id, loss_low_inr, loss_likely_inr, loss_high_inr FROM assets WHERE org_id = 1 "
                           "ORDER BY id").fetchall() == before
    after = rows()
    assert after != before and all(high <= 3_00_00_000 for _, _, _, high in after)   # Large high ₹3 crore at most
    with sqlite3.connect(copy) as con:
        band = con.execute("SELECT value FROM risk_settings WHERE org_id = 1 AND key = 'profile:turnover_band'").fetchone()
    assert band is not None and json.loads(band[0]) == "5cr_50cr"
    again = run_script(copy, "--apply")   # idempotent: nothing left to change, no second backup
    assert again.returncode == 0 and "nothing to change" in again.stdout
    assert rows() == after and len(list(tmp_path.glob("copy.db.before-reset-*"))) == 1


def test_reset_script_refuses_a_missing_database(tmp_path):
    result = run_script(tmp_path / "nope.db")
    assert result.returncode != 0 and "not found" in result.stderr


def test_reset_script_constants_match_the_app():
    import importlib.util
    from app.customer import business
    spec = importlib.util.spec_from_file_location("reset_demo_losses", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.BANDS == {key: turnover for key, (_, turnover) in profile.TURNOVER_BANDS.items()}
    assert module.SHARES == business.TURNOVER_SHARES
    assert (module.LOW_SHARE, module.HIGH_MULTIPLE) == (business.LOW_SHARE, business.HIGH_MULTIPLE)
    assert module.target("critical", "5cr_50cr") == tuple(business.loss_range(business.presets("5cr_50cr")["large"]).values())
