"""S7-T8: the audit log. Edits and imports appear with who / what / when; it is append-only
(app and database); each organisation sees only its own log."""
import json

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

import app.api.audit as audit_api
import app.api.inventory as inventory_api
import app.api.risk as risk_api
from app.db.models import AuditEntry, FrozenSnapshotError
from app.main import app
from tests.asgi_client import Client
from tests.fake_request import OWNER, VIEWER, as_user
from tests.test_csv_import import FakeRequest, csv_file


def log(who=VIEWER):
    return audit_api.audit_log(who)["entries"]


def test_audit_edit_shows_who_what_and_when(stored_db):
    with Session(stored_db) as db:
        from app.db.models import Asset
        web = db.get(Asset, "EIS-WEB-01")
        data = {"name": web.name, "asset_type": web.asset_type, "criticality_tier": "high", "internet_facing": web.internet_facing,
                "loss_low_inr": web.loss_low_inr, "loss_likely_inr": web.loss_likely_inr, "loss_high_inr": web.loss_high_inr,
                "software": [{"vendor": s.vendor, "product": s.product, "version": s.version} for s in web.software]}
    assert json.loads(inventory_api.edit_asset(OWNER, "EIS-WEB-01", data).body)["ok"]
    [entry] = log()
    assert entry["user"] == "owner@example.in" and entry["action"] == "asset.edit"
    assert entry["target"] == "Logistics Customer Portal (EIS-WEB-01)"
    assert entry["detail"] == {"changed": {"criticality_tier": ["critical", "high"]}}
    assert entry["at"].startswith("20")   # ISO date and time (UTC)


def test_audit_imports_and_other_changes_are_recorded(stored_db):
    import asyncio
    body = csv_file("Reception PC,desktop,medium,no,Asha,10000,20000,50000,Microsoft,Windows,11")
    response = asyncio.run(inventory_api.import_inventory(FakeRequest(body), "office.csv"))
    assert response.status_code == 200
    inventory_api.add_asset(OWNER, {"name": "New box", "asset_type": "server", "criticality_tier": "high", "internet_facing": False, "software": []})
    inventory_api.remove_asset(OWNER, "EIS-CRM-01")
    risk_api.set_controls(OWNER, {"answers": {"mfa": True}})
    risk_api.set_lambda_override(OWNER, "EIS-WEB-01", {"value": 0.5, "reason": "pen test"})
    actions = [e["action"] for e in log()]
    assert actions == ["lambda.override", "controls.change", "asset.delete", "asset.add", "inventory.import"]   # newest first
    imported = log()[-1]
    assert imported["target"] == "office.csv" and imported["detail"]["assets"] == 1
    failed = asyncio.run(inventory_api.import_inventory(FakeRequest(b"nonsense"), "bad.csv"))
    assert failed.status_code == 422 and len(log()) == 5   # a refused import changes nothing, so no entry


def test_audit_log_is_append_only_in_the_app_and_the_database(stored_db):
    inventory_api.remove_asset(OWNER, "EIS-CRM-01")
    with Session(stored_db) as db:
        entry = db.query(AuditEntry).one()
        entry.action = "nothing happened"
        with pytest.raises(FrozenSnapshotError):
            db.commit()
        db.rollback()
        db.delete(db.query(AuditEntry).one())
        with pytest.raises(FrozenSnapshotError):
            db.commit()
    for sql in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log"):
        with pytest.raises(Exception, match="append-only"):
            with stored_db.begin() as conn:
                conn.execute(text(sql))
    assert [e["action"] for e in log()] == ["asset.delete"]
    paths = app.openapi()["paths"]["/api/audit"]
    assert set(paths) == {"get"}   # no route can change or delete entries


def test_audit_each_org_sees_only_its_own_log(stored_db):
    inventory_api.remove_asset(OWNER, "EIS-CRM-01")
    assert log(as_user(org_id=2)) == []
    assert len(log()) == 1


def test_audit_logins_org_changes_and_exports_through_the_app(stored_db, monkeypatch):
    owner = Client(app)
    assert owner.signup("boss@example.in", "correct horse battery").status == 201
    code = owner.post("/api/orgs/current/invites", json={"role": "viewer"}).json()["code"]
    viewer = Client(app)
    assert viewer.post("/api/auth/signup", json={"email": "auditor@example.in", "password": "auditor password", "invite": code}).status == 201
    assert Client(app).login("auditor@example.in", "auditor password").status == 200
    assert owner.get("/api/export/findings.csv").status == 200
    entries = viewer.get("/api/audit").json()["entries"]   # an auditor (viewer) can read the log
    actions = [(e["action"], e["user"]) for e in entries]
    assert actions == [("export.download", "boss@example.in"), ("account.login", "auditor@example.in"),
                       ("account.signup", "auditor@example.in"), ("invite.create", "boss@example.in"),
                       ("account.signup", "boss@example.in")]
    assert viewer.post("/api/audit", json={}).status in (403, 405)
