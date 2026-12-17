"""R1-B: a real first run starts empty, onboarding asks about the business, and the numbers are believable.

- seed: the demo company only with DATA_MODE=demo / CRQ_SEED_DEMO=on; an existing database is never changed;
- sign-up / profile: business name, sector, people, exact turnover (optional), records kept;
- dashboard: the exact turnover sets the level; the "most years" words never contradict the average;
- other risks: scaled by people, sector, turnover, records and what was entered; payment fraud added;
- My Business: default size per kind of system and sector; no version asked for unknown or custom products.
"""
import math

import pytest
from hypothesis import given, strategies as st
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.db.seed as seed_module
from app import calibration
from app.customer import business, profile, summary
from app.db.models import Asset, Org
from app.main import app
from app.risk import scenarios
from tests.asgi_client import Client

EMAIL, PASSWORD = "owner@example.in", "a long enough password"
CA = {"business_name": "Sharma & Associates", "sector": "ca", "employees": 6, "turnover_inr": "2,00,00,000"}


def mean_ale(key, scale):
    """Expected yearly loss of one scenario without the simulation: chance a year × PERT mean."""
    inputs = scenarios.scenario_inputs(key, None, scale.get(key))
    low, likely, high = (inputs[f]["value"] for f in ("loss_low", "loss_likely", "loss_high"))
    return -math.expm1(-inputs["lambda"]["value"]) * (low + 4 * likely + high) / 6


@pytest.fixture
def client(empty_db):
    return Client(app)


# ---------- 1. a real install starts empty ----------
def test_real_first_run_has_no_demo_company(empty_db):
    with Session(empty_db) as db:
        assert db.scalar(select(Asset.id).limit(1)) is None
        assert db.get(Org, 1).name == seed_module.EMPTY_ORG_NAME


def test_demo_company_only_when_asked(monkeypatch):
    monkeypatch.setattr(seed_module, "DATA_MODE", "real")
    monkeypatch.delenv("CRQ_SEED_DEMO", raising=False)
    assert seed_module.demo_wanted() is False
    monkeypatch.setenv("CRQ_SEED_DEMO", "on")
    assert seed_module.demo_wanted() is True
    monkeypatch.delenv("CRQ_SEED_DEMO")
    monkeypatch.setattr(seed_module, "DATA_MODE", "demo")
    assert seed_module.demo_wanted() is True


def test_existing_database_is_never_changed(stored_db):
    with Session(stored_db) as db:
        before = sorted(db.scalars(select(Asset.id)))
        name = db.get(Org, 1).name
    seed_module.seed_assets(demo=False)   # a restart in real mode
    seed_module.seed_assets(demo=True)    # and in demo mode: nothing is added twice
    with Session(stored_db) as db:
        assert sorted(db.scalars(select(Asset.id))) == before and db.get(Org, 1).name == name


def test_first_summary_is_empty_and_honest(client):
    assert client.signup(EMAIL, PASSWORD).status == 201
    data = client.get("/api/v2/summary").json()
    assert data["systems"] == [] and data["has_assets"] is False and data["company"] == seed_module.EMPTY_ORG_NAME
    assert data["set_turnover"] is True


# ---------- 2. sign-up and the business profile ----------
def test_signup_asks_about_the_business(client):
    response = client.post("/api/auth/signup", json={"email": EMAIL, "password": PASSWORD, **CA})
    assert response.status == 201
    prof = client.get("/api/v2/profile").json()
    assert prof["business_name"] == "Sharma & Associates" and prof["sector"] == "ca" and prof["employees"] == 6
    assert prof["turnover_inr"] == 2_00_00_000 and prof["turnover_band"] is None and prof["records_band"] is None
    assert {item["key"] for item in prof["sectors"]} >= {"ca", "clinic", "manufacturing", "retail", "it", "school", "other"}
    assert client.get("/api/v2/summary").json()["company"] == "Sharma & Associates"


def test_signup_turnover_is_optional_and_checked(client):
    bad = client.post("/api/auth/signup", json={"email": EMAIL, "password": PASSWORD, "turnover_inr": "lots", "employees": 0})
    assert bad.status == 422 and len(bad.json()["errors"]) == 2
    assert client.get("/api/auth/status").json()["signup_open"] is True   # nothing was created
    ok = client.post("/api/auth/signup", json={"email": EMAIL, "password": PASSWORD, "business_name": "Shop"})
    assert ok.status == 201 and client.get("/api/v2/profile").json()["turnover_inr"] is None


def test_profile_change_and_exact_turnover_wins_over_the_band(client):
    client.signup(EMAIL, PASSWORD)
    saved = client.put("/api/v2/profile", json={"turnover_band": "5cr_50cr"}).json()
    assert saved["turnover_used"] == 20_00_00_000   # band only: its middle, as before
    saved = client.put("/api/v2/profile", json={"turnover_inr": 8_00_00_000, "sector": "clinic", "employees": "25",
                                                "records_band": "10k_1l"}).json()
    assert saved["ok"] and saved["turnover_used"] == 8_00_00_000 and saved["turnover_band"] == "5cr_50cr"
    assert client.put("/api/v2/profile", json={"sector": "bakery"}).status == 422
    assert client.put("/api/v2/profile", json={"turnover_inr": None}).json()["turnover_used"] == 20_00_00_000


def test_older_profiles_with_only_a_band_keep_working():
    assert profile.turnover_of("1_5cr_5cr") == 3_00_00_000 and profile.turnover_of({"turnover_band": "under_40l"}) == 25_00_000
    assert profile.turnover_of({"turnover_band": "5cr_50cr", "turnover_inr": 8_00_00_000}) == 8_00_00_000
    assert profile.turnover_of(None) is None and profile.turnover_of({}) is None and profile.turnover_of("nope") is None


# ---------- 3. dashboard numbers agree with each other ----------
def test_exact_turnover_sets_the_level():
    # the audit's clinic: ₹10.6 lakh a year was "Low" against the band middle (₹20 crore), it is 1.3% of ₹8 crore
    assert profile.risk_level(10_60_000, "5cr_50cr")["level"] == "Low"
    exact = profile.risk_level(10_60_000, {"turnover_band": "5cr_50cr", "turnover_inr": 8_00_00_000})
    assert exact["level"] == "Medium" and exact["share_of_turnover"] == pytest.approx(0.0132, abs=1e-4)
    assert "your figure" in exact["rule"]


@given(chance=st.floats(0.0001, 1.0), when_hit=st.floats(1.0, 1e9))
def test_range_words_never_contradict_the_average(chance, when_hit):
    """fix-8: chance × loss in such a year = the average, and the words always end with that average."""
    expected = chance * when_hit
    words = summary.range_words(chance, when_hit, expected)
    assert words.endswith(f"≈ {profile.rupees(expected)} a year.")
    assert "no loss expected" not in words


def test_summary_range_contains_the_expected_loss_or_says_why(client):
    client.post("/api/auth/signup", json={"email": EMAIL, "password": PASSWORD, **CA})
    data = client.get("/api/v2/summary").json()
    rng = data["likely_range"]
    assert rng["contains_expected"] == (rng["low"] <= data["expected_loss"] <= rng["high"])
    # fix-8: the words end with the same average (an account without systems has no words at all)
    assert rng["words"] == "" if not data["expected_loss"] else profile.rupees(data["expected_loss"]) in rng["words"]
    assert data["turnover_inr"] == 2_00_00_000 and data["share_of_turnover"] == pytest.approx(data["expected_loss"] / 2e7, abs=1e-4)


# ---------- 4. other risks fit the business ----------
def test_payment_fraud_is_a_labelled_scenario():
    assert "payment_fraud" in scenarios.SCENARIOS
    assert scenarios.SCENARIOS["payment_fraud"]["loss"][2] == 20_00_000   # ≈ the ₹19.5 lakh public median, as the high end
    entry = calibration.data()["constants"]["scenario.payment_fraud.loss"]
    assert entry["basis"] == "adjusted" and "india_incidents_2026" in entry["sources"]


def test_nothing_known_means_the_starter_defaults():
    for key, item in scenarios.business_scale().items():
        assert (item["lambda"], item["loss"], item["why"]) == (1.0, 1.0, [])
        assert scenarios.scenario_inputs(key, None, item)["lambda"]["value"] == pytest.approx(scenarios.SCENARIOS[key]["lambda"])


@given(people=st.integers(1, 5000), more=st.integers(0, 5000), turnover=st.floats(1e5, 1e11), bigger=st.floats(1, 100),
       sector=st.sampled_from([None, *profile.SECTORS]), records=st.sampled_from([None, *profile.RECORDS]))
def test_scale_grows_with_people_and_turnover_and_stays_in_bounds(people, more, turnover, bigger, sector, records):
    def scale(n, t):
        return scenarios.business_scale({"employees": n, "turnover_inr": t, "sector": sector, "records_band": records})
    base, more_people, richer = scale(people, turnover), scale(people + more, turnover), scale(people, min(turnover * bigger, 1e11))
    for key in scenarios.SCENARIOS:
        assert more_people[key]["lambda"] >= base[key]["lambda"] - 1e-9
        assert richer[key]["loss"] >= base[key]["loss"] - 1e-9
        assert scenarios.LAMBDA_RANGE[0] <= base[key]["lambda"] <= scenarios.LAMBDA_RANGE[1]
    assert sum(mean_ale(k, more_people) for k in scenarios.SCENARIOS) >= sum(mean_ale(k, base) for k in scenarios.SCENARIOS) - 1e-6
    assert sum(mean_ale(k, richer) for k in scenarios.SCENARIOS) >= sum(mean_ale(k, base) for k in scenarios.SCENARIOS) - 1e-6


@given(turnover=st.floats(1e5, 1e10), people=st.integers(1, 2000))
def test_scaled_scenarios_respect_the_turnover_cap(turnover, people):
    cap = profile.loss_cap(turnover)
    scale = scenarios.business_scale({"employees": people, "turnover_inr": turnover, "sector": "clinic", "records_band": "over_1l"})
    result = scenarios.scenario_results(scale=scale, iterations=2000, keep_losses=True, loss_cap=cap)
    for item in result["items"]:
        assert item["losses"].max() <= cap + 1e-6


def test_exposures_come_from_what_was_entered():
    from types import SimpleNamespace as N

    def asset(kind, vendor, product, version=""):
        return N(asset_type=kind, software=[N(vendor=vendor, product=product, version=version)])
    found = scenarios.exposures_of([asset("remote access", "AnyDesk", "AnyDesk"), asset("desktop", "Microsoft", "Windows", "10"),
                                    asset("nas", "Synology", "DiskStation Manager"), asset("messaging", "Meta", "WhatsApp Business"),
                                    asset("payment gateway", "Razorpay", "Payment Gateway")])
    assert found == ["nas", "old_windows", "online_payments", "remote_access", "whatsapp_business"]
    assert scenarios.exposures_of([asset("desktop", "Microsoft", "Windows", "11")]) == []


def test_clinic_and_ca_get_different_other_risks():
    ca = scenarios.business_scale({"employees": 6, "turnover_inr": 2e7, "sector": "ca"})
    clinic = scenarios.business_scale({"employees": 25, "turnover_inr": 8e7, "sector": "clinic", "records_band": "10k_1l"})
    total = {name: sum(mean_ale(k, s) for k in scenarios.SCENARIOS) for name, s in (("ca", ca), ("clinic", clinic))}
    assert total["clinic"] > 2 * total["ca"]


def test_totals_move_when_software_is_entered(client):
    client.post("/api/auth/signup", json={"email": EMAIL, "password": PASSWORD, **CA})
    before = client.get("/api/v2/summary").json()["expected_loss"]
    answers = {"accounting": "tallyprime", "email": "gmail", "computers": "win10", "website": "wordpress", "remote": "anydesk"}
    assert client.post("/api/v2/business/wizard", json={"answers": answers, "losses": {}}).status == 200
    after = client.get("/api/v2/summary").json()
    assert after["expected_loss"] >= 1.2 * before and len(after["systems"]) == 5
    used = {item["key"]: item for item in client.get("/api/risk/scenarios").json()["items"]}
    assert any("AnyDesk" in why for why in used["ransomware"]["adjusted_for"])


# ---------- 5. sizes per system; no version for unknown products ----------
def test_default_size_follows_the_system_and_the_sector():
    assert business.default_size("accounting") == "large" and business.default_size("website") == "small"
    assert business.default_size("computers") == "medium" and business.default_size("computers", "clinic") == "large"
    assert business.default_size("clinic_software", "clinic") == "large" and business.default_size("whatsapp") == "small"
    assert set(calibration.value("size_default.by_question")) == set(business.BY_ID)


def test_wizard_sizes_and_versions(client):
    client.post("/api/auth/signup", json={"email": EMAIL, "password": PASSWORD, "business_name": "CityCare Clinic",
                                          "sector": "clinic", "employees": 25, "turnover_inr": 8_00_00_000})
    questions = client.get("/api/v2/business/questions").json()
    by_id = {q["id"]: q for q in questions["questions"]}
    assert by_id["clinic_software"]["default_size"] == "large" and "I4C" in by_id["nas"]["hint"]
    assert {"whatsapp", "firewall", "nas", "clinic_software", "remote"} <= set(by_id)
    custom = next(c for c in by_id["clinic_software"]["choices"] if c["value"] == "custom")
    assert custom["asks_version"] is False
    answers = {"clinic_software": "custom", "email": "m365", "computers": "win11", "firewall": "fortigate",
               "whatsapp": "business_app", "payments": "razorpay"}
    assert client.post("/api/v2/business/wizard", json={"answers": answers, "losses": {}}).status == 200
    rows = {row["name"]: row for row in client.get("/api/inventory").json()["assets"]}
    assert rows["Patient system"]["loss_likely_inr"] == 40_00_000      # Large = 5% of ₹8 crore
    assert rows["WhatsApp Business"]["loss_likely_inr"] == 4_00_000     # Small = 0.5%
    assert rows["Patient system"]["needs_version"] is False            # custom-built: no version to ask
    assert rows["Office firewall / VPN"]["needs_version"] is True       # FortiOS: its version matters
