"""FIX-M2: the Dashboard, Action Plan and the habit answers work for real owners.

Two personas on a temporary EMPTY database (no internet):
A - a 6-person CA office (₹2 crore): TallyPrime, Gmail, Windows 10, WordPress 6.4.2, AnyDesk;
B - a 25-person clinic (₹8 crore): custom clinic software, Microsoft 365, Windows 11, FortiOS 7.0.12,
    WhatsApp Business, Razorpay.
Checks: tasks come from THEIR systems with steps; the Dashboard empty state; numbers agree between screens;
Mark done and the habit answers stay one answer; payment-safety questions; the score rule (Hypothesis).
"""
import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from app.customer import habits
from app.main import app
from tests.asgi_client import Client

PERSONAS = {
    "A": ({"business_name": "Sharma & Associates", "sector": "ca", "employees": 6, "turnover_inr": 2_00_00_000}, [
        ("Accounts computer", "desktop", "critical", False, ("Tally Solutions", "TallyPrime", "")),
        ("Company email", "email", "high", True, ("Google", "Workspace", "cloud")),
        ("Staff computers", "desktops and laptops", "high", False, ("Microsoft", "Windows", "10")),
        ("Company website", "website", "high", True, ("WordPress", "WordPress", "6.4.2")),
        ("Remote access", "remote access", "critical", True, ("AnyDesk", "AnyDesk", ""))]),
    "B": ({"business_name": "CityCare Clinic", "sector": "clinic", "employees": 25, "turnover_inr": 8_00_00_000}, [
        ("Patient system", "clinic software", "critical", False, ("", "Clinic software (custom-built)", "")),
        ("Company email", "email", "high", True, ("Microsoft", "365", "cloud")),
        ("Staff computers", "desktops and laptops", "high", False, ("Microsoft", "Windows", "11")),
        ("Office firewall / VPN", "firewall", "critical", True, ("Fortinet", "FortiOS", "7.0.12")),
        ("WhatsApp Business", "messaging", "high", True, ("Meta", "WhatsApp Business", "cloud")),
        ("Online payments", "payment gateway", "critical", True, ("Razorpay", "Payment Gateway", "cloud"))]),
}


def sign_up(client, who, with_systems=True):
    business, assets = PERSONAS[who]
    assert client.post("/api/auth/signup", json={"email": f"owner-{who.lower()}@example.in",
                                                 "password": "a long enough password", **business}).status == 201
    if with_systems:
        for name, kind, tier, net, (vendor, product, version) in assets:
            response = client.post("/api/inventory/assets", json={
                "name": name, "asset_type": kind, "criticality_tier": tier, "internet_facing": net,
                "loss_low_inr": 1e5, "loss_likely_inr": 4e5, "loss_high_inr": 12e5,
                "software": [{"vendor": vendor, "product": product, "version": version, "version_unknown": not version}]})
            assert response.status in (200, 201), response.body
    return client


@pytest.fixture
def client(empty_db):
    return Client(app)


def tasks_of(client):
    return client.get("/api/v2/actions").json()["tasks"]


def test_ca_office_gets_tasks_for_its_own_software(client):
    titles = {t["task"]: t for t in tasks_of(sign_up(client, "A"))}
    win10 = titles["Upgrade Windows 10 on Staff computers"]
    assert win10["urgent"] and any("Windows 11" in s for s in win10["steps"]) and any("ESU" in s for s in win10["steps"])
    anydesk = titles["Lock down AnyDesk remote access"]
    assert any("unattended" in s for s in anydesk["steps"]) and any("whitelist" in s for s in anydesk["steps"])
    assert "Find which version of AnyDesk you have" in titles and "Find which version of TallyPrime you have" in titles
    assert "Phone to confirm before paying to changed bank details" in titles and "Have a second person approve payments" in titles
    mfa = titles["Turn on 2-step login for email and remote access"]
    assert any("admin.google.com" in s for s in mfa["steps"])   # Gmail office: Google's steps
    assert not any("Remote Desktop" in t for t in titles)   # "wordpress" is not "rdp"
    for task in titles.values():
        assert 3 <= len(task["steps"]) <= 6 and task["why"] and task["time"] and task["saved_inr"] >= 0


def test_clinic_gets_different_tasks(client):
    titles = {t["task"]: t for t in tasks_of(sign_up(client, "B"))}
    forti = titles["Upgrade FortiOS 7.0.12 on Office firewall / VPN"]
    assert forti["urgent"] and any("7.4" in s for s in forti["steps"])
    assert "Turn on two-step verification in WhatsApp Business" in titles
    assert "Turn on 2-step login for your Razorpay dashboard" in titles
    assert "Ask the maker of Clinic software (custom-built) about security updates" in titles
    assert any("entra.microsoft.com" in s for s in titles["Turn on 2-step login for email and remote access"]["steps"])
    assert not any("Windows 10" in t or "AnyDesk" in t for t in titles)
    first = list(titles.values())[0]
    assert first["urgent"]   # urgent tasks come first


def test_dashboard_is_empty_until_systems_are_added(client):
    sign_up(client, "A", with_systems=False)
    data = client.get("/api/v2/summary").json()
    assert data["has_assets"] is False
    plan = client.get("/api/v2/actions").json()
    assert plan["has_systems"] is False and all(not t.get("asset_id") for t in plan["tasks"])


@pytest.mark.parametrize("who", ["A", "B"])
def test_numbers_agree_between_screens(client, who):
    sign_up(client, who)
    summary, plan = client.get("/api/v2/summary").json(), client.get("/api/v2/actions").json()
    assert summary["quickest_fix"]["key"] == plan["tasks"][0]["key"]   # "Do this first" = the plan's first task
    assert summary["open_tasks"] == len(plan["tasks"])
    where = summary["where"]
    ranked = [r for r in where if r["kind"] != "rest"]
    assert ranked and ranked == sorted(ranked, key=lambda r: -r["expected_loss"])
    assert summary["biggest_risk"]["name"] == where[0]["name"]   # Biggest risk = the first bar
    assert summary["habits_score"] == client.get("/api/v2/habits").json()["score"]
    total = sum(t["saved_inr"] for t in plan["tasks"])
    assert total > 0


def test_mark_done_and_habits_are_one_answer(client):
    sign_up(client, "A")
    assert client.put("/api/v2/actions/done", json={"key": "habit:pay_verify", "done": True}).json()["ok"]
    view = {q["key"]: q for q in client.get("/api/v2/habits").json()["questions"]}
    assert view["pay_verify"]["state"] == "yes"
    assert not any(t["key"] == "habit:pay_verify" for t in tasks_of(client))
    client.put("/api/v2/habits", json={"answers": {"pay_verify": False}})
    assert any(t["key"] == "habit:pay_verify" for t in tasks_of(client))
    client.put("/api/v2/habits", json={"answers": {"mfa": True}})
    done = client.get("/api/v2/actions").json()["done"]
    assert any(t["key"] == "control:mfa" for t in done)
    key = next(t["key"] for t in tasks_of(client) if t["key"].startswith("upgrade:"))
    assert client.put("/api/v2/actions/done", json={"key": key, "done": True}).json()["ok"]
    assert any(t["key"] == key for t in client.get("/api/v2/actions").json()["done"])


def test_habits_have_payment_questions_and_an_unanswered_state(client):
    sign_up(client, "B")
    data = client.get("/api/v2/habits").json()
    keys = [q["key"] for q in data["questions"]]
    assert {"pay_verify", "pay_dual"} <= set(keys) and data["total"] == len(habits.QUESTIONS) == 16
    assert all(q["state"] == "unanswered" for q in data["questions"]) and data["unanswered"] == 16
    after = client.put("/api/v2/habits", json={"answers": {"pay_dual": True, "logs": False, "wifi": "unsure"}}).json()
    states = {q["key"]: q["state"] for q in after["questions"]}
    assert states["pay_dual"] == "yes" and states["logs"] == "no" and states["wifi"] == "unsure"
    assert after["score"] == round(100 / 16) and after["unanswered"] == 13


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.dictionaries(st.sampled_from(list(habits.KINDS)), st.sampled_from([True, False, "unsure"])))
def test_score_is_yes_answers_out_of_all_questions(answers):
    yes = sum(1 for value in answers.values() if value is True)
    assert habits.score({k: v is True for k, v in answers.items()}) == round(100 * yes / len(habits.QUESTIONS))
    assert habits.check({"answers": answers}) == (answers, [])
