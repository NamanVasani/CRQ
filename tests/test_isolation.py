"""S7-T2: organisations and roles. Org A can never see or change org B's data, on any page, API
call or the WebSocket; roles limit what each person can do; invites and owners are safe.

Org A = organisation 1 with the seeded demo data (11 assets, Log4Shell findings, a snapshot).
Org B = a second, separate company. Requests go straight into the app (tests/asgi_client.py).
"""
import json
import re
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

import app.services.assessment as assessment
from app.db.models import Asset, Finding, Invite
from app.intel.ranges import load_nvd
from app.main import app
from tests.asgi_client import Client

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
A_EMAIL, B_EMAIL, PASSWORD = "owner-a@example.in", "owner-b@example.in", "correct horse battery"
B_ASSET = {"name": "B secret ledger", "asset_type": "server", "criticality_tier": "critical", "internet_facing": True,
           "loss_low_inr": "1,00,000", "loss_likely_inr": "2,00,000", "loss_high_inr": "9,00,000",
           "software": [{"vendor": "Bcorp", "product": "B-Only-Product", "version": "7.1"}]}


@pytest.fixture
def two_orgs(stored_db, monkeypatch):
    """Owner A (first account → org 1, the demo data) and owner B (a new, separate org)."""
    with Session(stored_db) as db:
        load_nvd(db, json.loads((FIXTURES / "nvd_log4shell.json").read_text()))
        db.commit()
        assessment.recalculate_risk(db)
    a, b = Client(app), Client(app)
    assert a.signup(A_EMAIL, PASSWORD).status == 201
    assert a.post("/api/assessments", json={}).status == 201
    monkeypatch.setenv("CRQ_SIGNUP", "open")   # B starts a new company of their own
    assert b.signup(B_EMAIL, PASSWORD).status == 201
    monkeypatch.delenv("CRQ_SIGNUP")
    assert b.post("/api/inventory/assets", json=B_ASSET).status == 201
    return a, b


def a_secrets(engine):
    """Strings that exist only in org A: asset ids and names, its software and its finding / snapshot ids."""
    with Session(engine) as db:
        assets = db.scalars(select(Asset).where(Asset.org_id == 1)).all()
        findings = db.scalars(select(Finding)).all()
        snapshots = [row[0] for row in db.execute(text("SELECT id FROM assessments WHERE org_id = 1"))]
    names = {a.id for a in assets} | {a.name for a in assets} | {"Apache Log4j", "CVE-2021-44228"}
    return names, [f.id for f in findings if f.asset_id.startswith("EIS")], snapshots


def get_paths_with(ids):
    """Every GET API path, with each {placeholder} filled by each of the given ids."""
    for path, methods in app.openapi()["paths"].items():
        if "get" not in methods or not path.startswith("/api/"):
            continue
        if "{" not in path:
            yield path
            continue
        for value in ids:
            yield re.sub(r"\{[^}]+\}", str(value), path)


def test_isolation_dashboards_show_only_their_own_org(two_orgs):
    a, b = two_orgs
    mine_a, mine_b = a.get("/api/dashboard").json(), b.get("/api/dashboard").json()
    assert len(mine_a["assets"]) == 11 and "B secret ledger" not in json.dumps(mine_a)
    assert [x["name"] for x in mine_b["assets"]] == ["B secret ledger"]
    assert mine_a["company"] == "Evergreen Infotech Solutions" and mine_b["company"] == f"{B_EMAIL}'s organisation"
    assert mine_b["aggregate_ale"] == round(mine_b["assets"][0]["ale"], 2)   # B's total is only B's asset


def test_isolation_org_b_never_sees_org_a_on_any_get_route(two_orgs, stored_db):
    a, b = two_orgs
    names, finding_ids, snapshot_ids = a_secrets(stored_db)
    assert finding_ids and snapshot_ids
    ids = sorted({"EIS-WEB-01", "EIS-DB-01", *finding_ids[:3], *snapshot_ids}, key=str)
    checked = 0
    for path in get_paths_with(ids):
        response = b.get(path)
        # An id B typed itself may be echoed back in an error message; anything else of A's is a leak.
        leaked = [name for name in names if name in response.body.decode("utf-8", "replace") and name not in path]
        assert not leaked, (path, leaked)
        checked += 1
    for path in ("/api/findings?include_not_affected=true", "/api/inventory/software?q=log4j", "/api/inventory/catalogue?q=apache",
                 "/api/inventory/catalogue?q=log4j", "/api/risk/explain?kind=asset&ref=EIS-WEB-01&field=ale",
                 f"/api/risk/explain?kind=snapshot&ref={snapshot_ids[0]}&field=total"):
        response = b.get(path)
        assert not [name for name in names if name in response.body.decode()], path
        checked += 1
    assert checked >= 40


def test_isolation_org_a_cannot_see_org_b_either(two_orgs):
    a, b = two_orgs
    b_id = b.get("/api/inventory").json()["assets"][0]["id"]
    for path in ("/api/inventory", "/api/dashboard", "/api/inventory/software", "/api/inventory/catalogue?q=B-Only",
                 "/api/findings", f"/api/risk/lambda/{b_id}", f"/api/risk/explain?kind=asset&ref={b_id}&field=ale"):
        body = a.get(path).body.decode()
        assert "B secret ledger" not in body and "B-Only-Product" not in body, path


def test_isolation_another_orgs_ids_are_not_found_and_unchanged(two_orgs, stored_db):
    a, b = two_orgs
    _, finding_ids, snapshot_ids = a_secrets(stored_db)
    assert b.get(f"/api/findings/{finding_ids[0]}").status == 404
    assert b.get(f"/api/assessments/{snapshot_ids[0]}").status == 404
    assert b.get(f"/api/assessments/{snapshot_ids[0]}/verify").status == 404
    assert b.get("/api/risk/lambda/EIS-WEB-01").status == 404
    assert b.put("/api/inventory/assets/EIS-WEB-01", json=B_ASSET).status == 404
    assert b.delete("/api/inventory/assets/EIS-WEB-01").status == 404
    assert b.put("/api/risk/lambda/EIS-WEB-01", json={"value": 99}).status == 404
    sw = a.get("/api/inventory/software?asset_id=EIS-WEB-01").json()["rows"][0]
    assert b.delete(f"/api/inventory/software/EIS-WEB-01/{sw['software_id']}").status == 404
    assert b.put(f"/api/inventory/software/EIS-WEB-01/{sw['software_id']}", json={"product": "X", "version": "1"}).status == 404
    assert b.post("/api/inventory/software", json=[{"asset_id": "EIS-WEB-01", "product": "Evil", "version": "1"}]).status == 422
    with Session(stored_db) as db:
        web = db.get(Asset, "EIS-WEB-01")
        assert web.name == "Logistics Customer Portal" and web.lambda_override is None and web.org_id == 1
        assert "Evil" not in [s.product for s in web.software]


def test_isolation_settings_and_snapshots_are_per_org(two_orgs):
    a, b = two_orgs
    before = a.get("/api/dashboard").json()["aggregate_ale"]
    assert b.put("/api/risk/controls", json={"answers": {"patching": True, "edr": True}}).status == 200
    assert b.put("/api/risk/scenarios/phishing", json={"lambda": 9}).status == 200
    assert a.get("/api/dashboard").json()["aggregate_ale"] == before
    assert not any(c["answer"] for c in a.get("/api/risk/controls").json()["controls"])
    phishing = next(i for i in a.get("/api/risk/scenarios").json()["items"] if i["key"] == "phishing")
    assert phishing["inputs"]["lambda"]["value"] != 9
    assert b.post("/api/assessments", json={}).status == 201
    a_list, b_list = a.get("/api/assessments").json()["assessments"], b.get("/api/assessments").json()["assessments"]
    assert len(a_list) == 1 and len(b_list) == 1 and a_list[0]["id"] != b_list[0]["id"]
    assert b.get(f"/api/assessments/{b_list[0]['id']}").json()["inputs"]["assets"][0]["name"] == "B secret ledger"


def test_isolation_same_asset_name_in_two_orgs_and_csv_import(two_orgs):
    a, b = two_orgs
    same = {**B_ASSET, "name": "Logistics Customer Portal"}   # A has this name; B may use it too
    assert b.post("/api/inventory/assets", json=same).status == 201
    assert a.post("/api/inventory/assets", json=B_ASSET).status == 201
    csv = ("asset_name,asset_type,criticality,internet_facing,product,version\r\n"
           "EIS-only name check,server,high,no,Thing,1\r\n").encode()
    assert b.post("/api/inventory/import?filename=x.csv", body=csv, headers={"content-type": "text/csv"}).status == 200
    assert "EIS-only name check" not in a.get("/api/inventory").body.decode()


def test_isolation_websocket_sends_only_your_org(two_orgs):
    a, b = two_orgs
    message = b.websocket(headers={"origin": "http://127.0.0.1:8002"})[1]["text"]
    assert "B secret ledger" in message and "Logistics" not in message and "EIS-WEB-01" not in message
    message = a.websocket()[1]["text"]
    assert "Logistics" in message and "B secret ledger" not in message


def test_isolation_live_push_is_per_org_and_drops_removed_members(two_orgs, stored_db, monkeypatch):
    import asyncio

    import app.api.live as live
    from app.auth.accounts import token_hash
    a, b = two_orgs

    class Browser:
        def __init__(self, client, org_id):
            self.received = []
            self.scope = {"state": {"user": {"id": 0, "email": "", "org_id": org_id, "role": "owner",
                                             "session": token_hash(client.cookies["crq_session"])}}}

        async def send_json(self, data):
            self.received.append(data)

        async def close(self, code=1000):
            pass

    sockets = set()
    monkeypatch.setattr(live, "clients", sockets)
    browser_a, browser_b = Browser(a, 1), Browser(b, 2)
    sockets.update({browser_a, browser_b})
    asyncio.run(live.push_dashboard())
    assert [x["name"] for x in browser_b.received[0]["assets"]] == ["B secret ledger"]
    assert len(browser_a.received[0]["assets"]) == 11
    b.post("/api/auth/logout")   # B logs out: the next push drops B's browser
    asyncio.run(live.push_dashboard())
    assert len(browser_b.received) == 1 and browser_b not in sockets and browser_a in sockets


def all_routes():
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            yield method.upper(), re.sub(r"\{[^}]+\}", "1", path)


# Changes any logged-in person may make: their own session, orgs and invites.
FOR_EVERYONE = {"/api/auth/login", "/api/auth/signup", "/api/auth/logout", "/api/orgs", "/api/orgs/switch", "/api/invites/accept",
                "/api/auth/login/2fa", "/api/auth/2fa/setup", "/api/auth/2fa/enable", "/api/auth/2fa/disable",   # S7-T9: your own 2FA
                # S8-T2: where your own alerts go
                "/api/alerts/channels/email", "/api/alerts/channels/telegram/link", "/api/alerts/channels/telegram/link/check",
                "/api/ai/explain", "/api/ai/language"}   # S8-T3: reads only; S8-T5: your own language


def invited(owner, role, email):
    code = owner.post("/api/orgs/current/invites", json={"role": role}).json()["code"]
    person = Client(app)
    assert person.post("/api/auth/signup", json={"email": email, "password": PASSWORD, "invite": code}).status == 201
    return person


def test_isolation_viewer_can_read_but_never_change(two_orgs):
    a, _ = two_orgs
    viewer = invited(a, "viewer", "viewer@example.in")
    assert len(viewer.get("/api/dashboard").json()["assets"]) == 11
    refused = 0
    for method, path in all_routes():
        if method == "GET" or path in FOR_EVERYONE:
            continue
        response = viewer.request(method, path, json={})
        assert response.status == 403, (method, path, response.status)
        refused += 1
    assert refused >= 15
    assert len(viewer.get("/api/dashboard").json()["assets"]) == 11


def test_isolation_analyst_edits_data_but_not_people(two_orgs):
    a, _ = two_orgs
    analyst = invited(a, "analyst", "analyst@example.in")
    assert analyst.post("/api/inventory/assets", json={**B_ASSET, "name": "Analyst asset"}).status == 201
    assert analyst.put("/api/risk/controls", json={"answers": {"mfa": True}}).status == 200
    for method, path, body in (("GET", "/api/orgs/current/members", None), ("POST", "/api/orgs/current/invites", {"role": "owner"}),
                               ("PUT", "/api/orgs/current", {"name": "x"}), ("PUT", "/api/orgs/current/members/1", {"role": "viewer"}),
                               ("DELETE", "/api/orgs/current/members/1", None)):
        assert analyst.request(method, path, json=body).status == 403, path


def test_isolation_invites_work_once_and_are_stored_as_fingerprints(two_orgs, stored_db):
    a, _ = two_orgs
    response = a.post("/api/orgs/current/invites", json={"role": "viewer"})
    code = response.json()["code"]
    with Session(stored_db) as db:
        assert code not in [i.code_hash for i in db.scalars(select(Invite))]
    first = Client(app)
    assert first.post("/api/auth/signup", json={"email": "one@example.in", "password": PASSWORD, "invite": code}).status == 201
    assert first.get("/api/auth/me").json()["org"] == {"id": 1, "name": "Evergreen Infotech Solutions", "role": "viewer"}
    again = Client(app).post("/api/auth/signup", json={"email": "two@example.in", "password": PASSWORD, "invite": code})
    assert again.status == 403
    assert Client(app).post("/api/auth/signup", json={"email": "three@example.in", "password": PASSWORD, "invite": "guess"}).status == 403
    with Session(stored_db) as db:
        db.execute(text("UPDATE invites SET expires_at = '2000-01-01'"))
        db.commit()
    assert a.get("/api/orgs/current/invites").json()["invites"][0]["status"] == "used"


def test_isolation_last_owner_stays_and_removed_member_loses_access_at_once(two_orgs):
    a, _ = two_orgs
    me = a.get("/api/orgs/current/members").json()["members"][0]
    assert a.put(f"/api/orgs/current/members/{me['user_id']}", json={"role": "viewer"}).status == 422
    assert a.delete(f"/api/orgs/current/members/{me['user_id']}").status == 422
    analyst = invited(a, "analyst", "leaver@example.in")
    leaver = next(m for m in a.get("/api/orgs/current/members").json()["members"] if m["email"] == "leaver@example.in")
    assert analyst.get("/api/dashboard").status == 200
    assert a.put(f"/api/orgs/current/members/{leaver['user_id']}", json={"role": "viewer"}).status == 200
    assert analyst.post("/api/inventory/assets", json=B_ASSET).status == 403   # now a viewer, at once
    assert a.delete(f"/api/orgs/current/members/{leaver['user_id']}").status == 200
    assert analyst.get("/api/dashboard").status == 403   # no org left: no data at all
    assert "Logistics" not in analyst.get("/api/inventory").body.decode()


def test_isolation_switching_orgs_only_to_your_own(two_orgs):
    a, b = two_orgs
    code = b.post("/api/orgs/current/invites", json={"role": "viewer"}).json()["code"]
    assert a.post("/api/invites/accept", json={"code": code}).status == 200   # e.g. a CA firm with two clients
    orgs = a.get("/api/orgs").json()["orgs"]
    assert [(o["id"], o["role"]) for o in orgs] == [(1, "owner"), (2, "viewer")]
    assert a.post("/api/orgs/switch", json={"org_id": 2}).status == 200
    assert [x["name"] for x in a.get("/api/dashboard").json()["assets"]] == ["B secret ledger"]
    assert a.post("/api/inventory/assets", json={**B_ASSET, "name": "nope"}).status == 403   # viewer in org 2
    assert b.post("/api/orgs/switch", json={"org_id": 1}).status == 404   # B is not in org 1
    assert len(b.get("/api/dashboard").json()["assets"]) == 1
    created = b.post("/api/orgs", json={"name": "B's second client"})
    assert created.status == 201 and b.get("/api/dashboard").json()["assets"] == []


def test_isolation_data_without_an_org_is_refused(stored_db):
    with Session(stored_db) as db:
        db.add(Asset(id="NO-ORG", name="x", asset_type="x", criticality_tier="high", internet_facing=False))
        with pytest.raises(ValueError, match="without an organisation"):
            db.flush()
