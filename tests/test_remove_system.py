"""My Business "I don't use this": removing a system takes everything of it out, and Undo puts it back exactly.

Cases: several programs, Undo (also twice, too late, after the name came back, by another business), pressed twice, removed in
another tab, viewer, another business's id, the last system, the same name in a later CSV, alerts shared with other
systems, ticks / dismissals / planner lines, two requests at the same time, a recalculation running meanwhile."""
import json
import threading

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.db.models import Alert, AlertChannel, AlertDelivery, AuditEntry, CVEIntel, Explanation
from app.inventory import removal
from app.risk.settings import write_setting
from app.services import assessment
from tests.test_isolation import A_EMAIL, invited, two_orgs  # noqa: F401  (pytest fixture)

WEB = "EIS-WEB-01"
KEEPS_HISTORY = {"audit_log", "assessments"}   # append-only


def plan(client):
    return client.get("/api/v2/actions").json()


def figure(client):
    return client.get("/api/v2/summary").json()["expected_loss"]


def dump(engine):
    """Every row of every table a removal may touch, without the parts that only say when it was worked out."""
    out = {}
    with engine.connect() as conn:
        for (table,) in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")).all():
            if table in KEEPS_HISTORY or table.startswith("sqlite_") or table == "user_sessions":
                continue
            rows = [dict(r) for r in conn.execute(text(f"SELECT * FROM {table}")).mappings()]
            for row in rows:
                for column in ("updated_at", *(("id", "created_at") if table == "findings" else ())):
                    row.pop(column, None)
                if table == "alerts":   # the order of the systems inside an alert does not matter
                    row["detail"] = sorted(json.dumps(a, sort_keys=True) for a in json.loads(row["detail"])["assets"])
                    row.pop("title")
                if row.get("key") == "alerts:resolved":   # a list that is used as a set
                    row["value"] = sorted(json.loads(row["value"]), key=str)
            out[table] = sorted(json.dumps(row, sort_keys=True, default=str) for row in rows)
    return out


def mentions(engine, asset_id):
    """The tables that still name the system."""
    found = set()
    with engine.connect() as conn:
        for (table,) in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")).all():
            if any(asset_id in str(value) for row in conn.execute(text(f"SELECT * FROM {table}")) for value in row):
                found.add(table)
    return found


def settings_of(db):
    return {key: json.loads(value) for key, value in db.execute(text("SELECT key, value FROM risk_settings WHERE org_id = 1")).all()}


@pytest.fixture
def owner(two_orgs, stored_db):  # noqa: F811
    """The demo business with everything a system can leave behind: alerts (shared and its own, sent and dismissed), ticks, a
    fixed line, an explanation and a planner option."""
    client, _ = two_orgs
    with Session(stored_db) as db:
        cves = [c["cve_id"] for a in client.get("/api/dashboard").json()["assets"] if a["id"] == WEB for c in a["cves"]]
        assert cves
        db.execute(update(CVEIntel).where(CVEIntel.cve_id.in_(cves)).values(kev=True, dos_only=False))
        db.commit()
        assessment.recalculate_risk(db, org_id=1)
        rows = db.scalars(select(Alert).where(Alert.org_id == 1)).all()
        own = next(a for a in rows if [x["id"] for x in json.loads(a.detail)["assets"]] == [WEB])
        shared = Alert(org_id=1, kind="kev", cve_id="CVE-2099-7777", title="x", created_at="2026-12-30T00:00:00+00:00", detail=json.dumps(
            {"assets": [{"id": WEB, "name": "Web", "software": ["X 1"], "label": "affected"},
                        {"id": "EIS-DB-01", "name": "DB", "software": ["X 1"], "label": "affected"}], "date_added": "2026-12-30"}))
        channel = AlertChannel(user_id=1, org_id=1, channel="email", destination=A_EMAIL, created_at="2026-12-30")
        db.add_all([shared, channel])
        db.flush()
        db.add(AlertDelivery(alert_id=own.id, channel_id=channel.id, status="sent", attempts=1, last_try_at="2026-12-30", sent_at="2026-12-30"))
        db.add(Explanation(key="k", org_id=1, asset_id=WEB, cve_id=cves[0], language="en", model="m", source="template", text="t",
                           facts="{}", created_at="2026-12-30"))
        write_setting(db, 1, "actions:done", {f"remote:{WEB}:1": "2026-12-30", "control:mfa": "2026-12-30", "remote:EIS-DB-01:2": "2026-12-30"})
        write_setting(db, 1, "actions:fixed", {f"{WEB}:update:X": {"asset_id": WEB, "on": "2026-12-30", "task": "X is now 2"}})
        write_setting(db, 1, "alerts:resolved", [own.id, f"{shared.id}:{WEB}", f"{shared.id}:EIS-DB-01"])
        write_setting(db, 1, "alerts:auto_resolved", {f"{own.id}:{WEB}": [WEB, cves[0]]})
        write_setting(db, 1, "planner:options", [
            {"name": "only web", "cost_inr": 1, "fixes": [{"asset_id": WEB, "cve_id": cves[0]}], "controls": []},
            {"name": "web and mfa", "cost_inr": 1, "fixes": [{"asset_id": WEB, "cve_id": cves[0]}], "controls": ["mfa"]}])
        db.commit()
    return client


def test_everything_of_the_system_goes_and_undo_puts_it_back(owner, stored_db):
    before, money, tasks = dump(stored_db), figure(owner), plan(owner)
    mine = next(a for a in owner.get("/api/inventory").json()["assets"] if a["id"] == WEB)
    assert len(mine["software"]) >= 2   # a system with several programs goes as a whole
    gone = owner.delete(f"/api/inventory/assets/{WEB}")
    answer = gone.json()
    assert gone.status == 200 and answer["ok"] and answer["name"] == mine["name"] and answer["left"] == 10
    assert answer["programs"] == len(mine["software"])
    assert mentions(stored_db, WEB) <= KEEPS_HISTORY                          # no orphan rows
    for path in ("/api/inventory", "/api/v2/summary", "/api/v2/actions", "/api/v2/alerts", "/api/dashboard"):
        shown = json.dumps(owner.get(path).json(), ensure_ascii=False).replace(f"You removed {mine['name']} ({WEB})", "")   # "What changed recently"
        assert WEB not in shown and mine["name"] not in shown, path
    for page in ("/report", "/summary", "/summary?for=insurer"):
        body = owner.get(page).body.decode().replace(f"You removed {mine['name']}", "")
        assert mine["name"] not in body, page
    assert figure(owner) < money
    with Session(stored_db) as db:
        shared = db.scalar(select(Alert).where(Alert.cve_id == "CVE-2099-7777"))
        assert [a["id"] for a in json.loads(shared.detail)["assets"]] == ["EIS-DB-01"] and "one of your assets" in shared.title
        settings = settings_of(db)
        assert settings["actions:done"] == {"control:mfa": "2026-12-30", "remote:EIS-DB-01:2": "2026-12-30"}
        assert settings["alerts:resolved"] == [f"{shared.id}:EIS-DB-01"] and "actions:fixed" not in settings
        assert [o["name"] for o in settings["planner:options"]] == ["web and mfa"]
        assert db.scalar(select(AuditEntry.target).where(AuditEntry.action == "asset.delete")) == f"{mine['name']} ({WEB})"

    back = owner.post("/api/inventory/assets/undo", json={"undo": answer["undo"]})
    assert back.status == 200 and back.json()["name"] == mine["name"]
    after = dump(stored_db)
    assert {t: [r for r in rows if r not in after[t]] for t, rows in before.items() if rows != after[t]} == {}
    assert figure(owner) == money and [t["key"] for t in plan(owner)["tasks"]] == [t["key"] for t in tasks["tasks"]]
    again = owner.post("/api/inventory/assets/undo", json={"undo": answer["undo"]})   # a double click on Undo
    assert again.status == 200 and len(owner.get("/api/inventory").json()["assets"]) == 11


def test_undo_keeps_what_happened_meanwhile(owner, stored_db):
    """A new tick was made, and the deleted alert's number was given to a new alert."""
    with Session(stored_db) as db:
        last = db.scalars(select(Alert).order_by(Alert.id.desc())).first()
        detail = json.loads(last.detail)
        detail["assets"] = [a for a in detail["assets"] if a["id"] == WEB]   # now the newest alert is only about this system
        last.detail = json.dumps(detail)
        write_setting(db, 1, "alerts:resolved", [f"{last.id}:{WEB}"])
        db.commit()
        number, cve = last.id, last.cve_id
    answer = owner.delete(f"/api/inventory/assets/{WEB}").json()
    with Session(stored_db) as db:
        db.add(Alert(id=number, org_id=1, kind="kev", cve_id="CVE-2099-1", title="t", created_at="2026-12-31",
                     detail=json.dumps({"assets": [{"id": "EIS-DB-01", "name": "DB", "software": [], "label": "affected"}]})))
        write_setting(db, 1, "actions:done", {"control:edr": "2026-12-31"})
        db.commit()
    assert owner.post("/api/inventory/assets/undo", json={"undo": answer["undo"]}).status == 200
    with Session(stored_db) as db:
        restored = db.scalar(select(Alert).where(Alert.cve_id == cve))
        assert restored.id != number and db.get(Alert, number).cve_id == "CVE-2099-1"
        assert settings_of(db)["alerts:resolved"] == [f"{restored.id}:{WEB}"]
        assert settings_of(db)["actions:done"] == {"control:edr": "2026-12-31", f"remote:{WEB}:1": "2026-12-30"}


def test_pressed_twice_or_already_removed_in_another_tab(owner):
    assert owner.delete(f"/api/inventory/assets/{WEB}").status == 200
    second = owner.delete(f"/api/inventory/assets/{WEB}")
    assert second.status == 404 and second.json()["code"] == "not_found"
    assert len(owner.get("/api/inventory").json()["assets"]) == 10


def test_two_requests_at_the_same_moment_remove_once(two_orgs, stored_db):  # noqa: F811
    results = []

    def go():
        with Session(stored_db) as db:
            results.append(removal.remove(db, 1, WEB))
    threads = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(r is not None for r in results) == 1 and len(results) == 4


def test_a_recalculation_running_meanwhile_does_not_fail(two_orgs, stored_db):  # noqa: F811
    errors = []

    def recalculate():
        try:
            for _ in range(3):
                with Session(stored_db) as db:
                    assessment.recalculate_risk(db, org_id=1)
        except Exception as problem:   # noqa: BLE001
            errors.append(problem)
    worker = threading.Thread(target=recalculate)
    worker.start()
    for asset_id in ("EIS-WEB-01", "EIS-DB-01", "EIS-VPN-01"):
        with Session(stored_db) as db:
            assert removal.remove(db, 1, asset_id)
    worker.join()
    assert errors == []
    with Session(stored_db) as db:
        assessment.recalculate_risk(db, org_id=1)
    assert mentions(stored_db, "EIS-DB-01") <= KEEPS_HISTORY


def test_viewer_and_other_business(two_orgs):  # noqa: F811
    a, b = two_orgs
    viewer = invited(a, "viewer", "look@example.in")
    assert viewer.delete(f"/api/inventory/assets/{WEB}").status == 403
    assert b.delete(f"/api/inventory/assets/{WEB}").status == 404
    assert b.delete("/api/inventory/assets/nope").status == 404
    token = a.delete(f"/api/inventory/assets/{WEB}").json()["undo"]
    assert viewer.post("/api/inventory/assets/undo", json={"undo": token}).status == 403
    assert b.post("/api/inventory/assets/undo", json={"undo": token}).status == 404   # the token works for its own business only
    for wrong in (None, "x", 5, ["a"]):
        assert a.post("/api/inventory/assets/undo", json={"undo": wrong}).status == 404
    assert a.post("/api/inventory/assets/undo", json={"undo": token}).status == 200


def test_undo_too_late(owner, monkeypatch):
    token = owner.delete(f"/api/inventory/assets/{WEB}").json()["undo"]
    monkeypatch.setattr(removal, "UNDO_SECONDS", -1)
    removal._kept[token]["until"] = 0
    late = owner.post("/api/inventory/assets/undo", json={"undo": token})
    assert late.status == 404 and "too late" in late.json()["errors"][0]


def test_the_last_system_leaves_an_empty_account(two_orgs):  # noqa: F811
    _, b = two_orgs
    [only] = b.get("/api/inventory").json()["assets"]
    answer = b.delete(f"/api/inventory/assets/{only['id']}").json()
    assert answer["left"] == 0
    data = b.get("/api/v2/summary").json()
    assert data["has_assets"] is False and data["expected_loss"] == 0 and data["systems"] == []
    assert plan(b)["has_systems"] is False and b.get("/api/v2/alerts").json()["alerts"] == []
    for page in ("/report", "/summary", "/summary?for=insurer"):
        assert b.get(page).status == 200
    assert b.post("/api/inventory/assets/undo", json={"undo": answer["undo"]}).status == 200
    assert [a["name"] for a in b.get("/api/inventory").json()["assets"]] == [only["name"]]


def test_the_same_system_in_a_later_csv_is_a_new_one(owner, stored_db):
    mine = next(a for a in owner.get("/api/inventory").json()["assets"] if a["id"] == WEB)
    token = owner.delete(f"/api/inventory/assets/{WEB}").json()["undo"]
    rows = ["asset_name,asset_type,criticality,internet_facing,owner,loss_low_inr,loss_likely_inr,loss_high_inr,vendor,product,version"]
    rows += [f"{mine['name']},{mine['asset_type']},high,yes,,,,,{s['vendor']},{s['product']},{s['version'] or ''}" for s in mine["software"]]
    sent = owner.post("/api/inventory/import?filename=a.csv", body="\n".join(rows).encode(), headers={"content-type": "text/csv"})
    assert sent.status == 200, sent.body
    new = next(a for a in owner.get("/api/inventory").json()["assets"] if a["name"] == mine["name"])
    assert new["id"] != WEB
    assert not [t for t in plan(owner)["done"] if t.get("asset_id") == new["id"]]   # old ticks do not come back
    clash = owner.post("/api/inventory/assets/undo", json={"undo": token})         # the name is taken: nothing is doubled
    assert clash.status == 409 and mine["name"] in clash.json()["errors"][0]
    assert mentions(stored_db, WEB) <= KEEPS_HISTORY
