"""WF-1: the backend behind the wireframe screens.

- GET  /api/v2/simulation: the Loss simulation chart counts every simulated year once, in most / worse / bad bins;
- POST /api/v2/whatif: "What if I fix…" gives a lower expected loss for open tasks, and refuses unknown keys;
- GET  /api/v2/reports/sent: "Sent before" lists the reports this business opened.
"""
import pytest

from app.main import app
from tests.asgi_client import Client
from tests.test_fix_m2 import sign_up


@pytest.fixture
def client(empty_db):
    return Client(app)


def test_simulation_bins_cover_every_year_and_are_ordered(client):
    sign_up(client, "A")
    data = client.get("/api/v2/simulation").json()
    assert data["years"] > 0 and data["bins"]
    assert sum(row["count"] for row in data["bins"]) == data["years"]
    bands = [row["band"] for row in data["bins"]]
    order = {"most": 0, "worse": 1, "bad": 2}
    assert [order[b] for b in bands] == sorted(order[b] for b in bands)
    assert data["p75"] <= data["p95"] <= data["top"]
    assert data["cap"] == 2_00_00_000   # the turnover the owner gave


def test_simulation_with_no_systems_is_empty_not_an_error(client):
    sign_up(client, "A", with_systems=False)
    response = client.get("/api/v2/simulation")
    assert response.status == 200
    assert "bins" in response.json()


@pytest.mark.usefixtures("scenarios_counted")   # a new account has no systems: only answered scenarios can be lowered
def test_what_if_lowers_the_expected_loss_and_agrees_with_the_dashboard(client):
    sign_up(client, "A")
    tasks = client.get("/api/v2/actions").json()["tasks"]
    expected = client.get("/api/v2/summary").json()["expected_loss"]
    none = client.post("/api/v2/whatif", json={"keys": []}).json()
    assert none["ok"] and none["saved"] == 0 and none["before"] == none["after"] == round(expected, 2)
    keys = [task["key"] for task in tasks[:2]]
    some = client.post("/api/v2/whatif", json={"keys": keys}).json()
    assert some["ok"] and some["saved"] > 0
    assert some["after"] == pytest.approx(some["before"] - some["saved"])
    every = client.post("/api/v2/whatif", json={"keys": [task["key"] for task in tasks]}).json()
    assert every["saved"] >= some["saved"] and every["after"] >= 0


def test_what_if_refuses_unknown_tasks_and_bad_bodies(client):
    sign_up(client, "A")
    assert client.post("/api/v2/whatif", json={"keys": ["nope"]}).status == 422
    assert client.post("/api/v2/whatif", json={"keys": "nope"}).status == 422


def test_reports_sent_lists_opened_reports(client):
    sign_up(client, "A")
    assert client.get("/api/v2/reports/sent").json()["sent"] == []
    assert client.get("/summary").status == 200
    assert client.get("/summary?for=insurer").status == 200
    sent = client.get("/api/v2/reports/sent").json()["sent"]
    assert [row["report"] for row in sent] == ["Insurer / bank report", "Owner summary"]
    assert client.get("/report").status == 200
    assert client.get("/api/v2/reports/sent").json()["sent"][0]["report"] == "IT detail report"


def test_alert_dismiss_moves_it_to_resolved_and_back(empty_db, client):
    import json

    from sqlalchemy.orm import Session

    from app.clock import utcnow
    from app.db.models import Alert
    sign_up(client, "A")
    with Session(empty_db) as db:
        db.add(Alert(org_id=1, kind="kev", cve_id="CVE-2024-0001", title="t", created_at=utcnow(),
                     detail=json.dumps({"assets": [{"id": "x", "name": "Company website", "software": ["WordPress"], "label": "affected"}]})))
        db.commit()
    data = client.get("/api/v2/alerts").json()
    alert = data["alerts"][0]
    assert alert["resolved"] is False and data["new"] == 1
    assert client.put("/api/v2/alerts/resolved", json={"id": alert["id"], "resolved": True}).status == 200
    data = client.get("/api/v2/alerts").json()
    assert data["alerts"][0]["resolved"] is True and data["new"] == 0
    assert client.put("/api/v2/alerts/resolved", json={"id": alert["id"], "resolved": False}).status == 200
    assert client.get("/api/v2/alerts").json()["alerts"][0]["resolved"] is False
    assert client.put("/api/v2/alerts/resolved", json={"id": 999, "resolved": True}).status == 404
    assert client.put("/api/v2/alerts/resolved", json={"id": "1", "resolved": True}).status == 422


def test_profile_keeps_how_the_business_takes_payments(client):
    sign_up(client, "A", with_systems=False)
    view = client.get("/api/v2/profile").json()
    assert view["payments"] == [] and {m["key"] for m in view["payment_methods"]} >= {"upi", "cash"}
    assert client.put("/api/v2/profile", json={"payments": ["upi", "cards"], "employees": 7}).status == 200
    view = client.get("/api/v2/profile").json()
    assert view["payments"] == ["upi", "cards"] and view["employees"] == 7
    assert client.put("/api/v2/profile", json={"payments": ["bitcoin"]}).status == 422
    assert client.put("/api/v2/profile", json={"payments": []}).status == 200
    assert client.get("/api/v2/profile").json()["payments"] == []
