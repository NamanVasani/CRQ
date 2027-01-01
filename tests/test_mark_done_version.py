"""Mark done on an update asks for the new version (14 cases, Dec 2026).

The ₹ risk drops only when the owner tells CRQ the real new version and CRQ can check that it is safe."""
import importlib
import json
from pathlib import Path

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.auth import ratelimit
from app.customer import actions
from app.db.models import Asset, CVEIntel, VulnRange, asset_software
from app.intel.ranges import mark_complete
from app.intel.software_status import asset_status
from app.main import app
from app.services.assessment import recalculate_risk
from tests.asgi_client import Client
from tests.other_names import load_other_names
from tests.test_fix_m2 import sign_up

CPE = "cpe:2.3:a:apache:http_server"
RANGES = [   # (CVE, exact, start, start incl., end, end incl., attacked now)
    ("CVE-2021-41773", "2.4.49", None, True, None, False, True),
    ("CVE-2021-42013", None, "2.4.49", True, "2.4.50", True, False),
    ("CVE-2024-38476", None, None, True, "2.4.60", False, False),
]
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(empty_db):
    actions._plans.clear()
    return Client(app)


def add_system(client, name, vendor, product, version, kind="web server"):
    response = client.post("/api/inventory/assets", json={
        "name": name, "asset_type": kind, "criticality_tier": "critical", "internet_facing": True,
        "loss_low_inr": 2e5, "loss_likely_inr": 8e5, "loss_high_inr": 30e5,
        "software": [{"vendor": vendor, "product": product, "version": version, "version_unknown": not version}]})
    assert response.status in (200, 201), response.body


def load_ranges(engine, ranges=RANGES, cpe=CPE):
    with Session(engine) as db:
        for number, (cve, exact, start, s_inc, end, e_inc, kev) in enumerate(ranges):
            db.add(VulnRange(cve_id=cve, source="nvd", record_id=cve, product=cpe, version_exact=exact,
                             version_start=start, start_including=s_inc, version_end=end, end_including=e_inc,
                             loaded_at="2026-12-31"))
            db.merge(CVEIntel(cve_id=cve, epss=0.6 - number * 0.1, cvss=9.8, cvss_version="3.1", kev=kev,
                              kev_date_added="2026-12-30" if kev else "", dos_only=False))
        mark_complete(db, cpe)   # C2: these rows are the product's own full list
        load_other_names(db, cpe)
        db.commit()
        recalculate_risk(db)
    actions._plans.clear()


def web_shop(client, engine, version="2.4.49", who="A"):
    sign_up(client, who, with_systems=False)
    add_system(client, "Web server", "Apache", "HTTP Server", version)
    load_ranges(engine)
    return client


def plan(client):
    actions._plans.clear()
    return client.get("/api/v2/actions").json()


def expected(client):
    return client.get("/api/v2/summary").json()["expected_loss"]


def task_of(client, prefix):
    return next(t for t in plan(client)["tasks"] if t["key"].startswith(prefix))


def status_of(engine, name="Web server"):
    with Session(engine) as db:
        return asset_status(db, db.scalar(select(Asset).where(Asset.name == name)))["status"]


def confirm(client, key, version, anyway=False):
    return client.post("/api/v2/actions/version", json={"key": key, "version": version, "save_anyway": anyway})


def web_alerts(client):
    return [a for a in client.get("/api/v2/alerts").json()["alerts"] if a["things"] == ["Web server"]]


def test_case1_safe_version_drops_the_promised_rupees_and_clears_everything(client, empty_db):
    web_shop(client, empty_db)
    task = task_of(client, "update:")
    assert task["needs_version"] and task["pick"]["entry_id"] == "apache-apache-http-server"
    assert task["pick"]["current"] == "2.4.49" and task["target_version"] == "2.4.60 or newer"
    assert status_of(empty_db) == "problems"
    assert web_alerts(client) and not web_alerts(client)[0]["resolved"]
    assert client.put("/api/v2/actions/done", json={"key": task["key"], "done": True}).status == 409
    before = expected(client)
    response = confirm(client, task["key"], "2.4.62")
    assert response.status == 200, response.body
    data = response.json()
    assert data["ok"] and data["safe"] and data["before"] == pytest.approx(before, abs=0.01)
    after = expected(client)
    assert data["after"] == pytest.approx(after, abs=0.01)
    assert before - after == pytest.approx(task["saved_inr"], abs=1.0)   # the promised ₹ is the real Dashboard drop
    assert not [t for t in plan(client)["tasks"] if t["key"].startswith("update:")]
    assert status_of(empty_db) == "checked_ok"
    assert all(a["resolved"] for a in web_alerts(client))
    assert [r["version"] for r in client.get("/api/inventory/software").json()["rows"]] == ["2.4.62"]


def test_case2_newer_but_still_at_risk_is_refused_then_can_be_saved_anyway(client, empty_db):
    web_shop(client, empty_db)
    task = task_of(client, "update:")
    before = expected(client)
    response = confirm(client, task["key"], "2.4.55")
    assert response.status == 409
    data = response.json()
    assert data["code"] == "still_at_risk" and data["count"] == 1
    assert data["errors"] == ["Still at risk — version 2.4.55 still has 1 known weakness. Update to 2.4.60 or newer."]
    assert expected(client) == pytest.approx(before, abs=0.01)
    assert client.get("/api/inventory/software").json()["rows"][0]["version"] == "2.4.49"
    saved = confirm(client, task["key"], "2.4.55", anyway=True)
    assert saved.status == 200 and saved.json()["safe"] is False and saved.json()["still_at_risk"]
    assert client.get("/api/inventory/software").json()["rows"][0]["version"] == "2.4.55"
    again = task_of(client, "update:")
    assert again["key"] != task["key"] and again["target_version"] == "2.4.60 or newer" and "2.4.55" in again["task"]
    assert expected(client) <= before


@pytest.mark.parametrize("version, words", [("2.4.49", "the same version"), ("2.4.40", "older than")])
def test_case3_same_or_older_version_is_refused(client, empty_db, version, words):
    web_shop(client, empty_db)
    response = confirm(client, task_of(client, "update:")["key"], version)
    assert response.status == 422 and response.json()["code"] == "not_newer" and words in response.json()["errors"][0]
    assert client.get("/api/inventory/software").json()["rows"][0]["version"] == "2.4.49"


def test_case4_version_chore_opens_the_picker_and_makes_matches_real(client, empty_db):
    web_shop(client, empty_db, version="")
    chore = task_of(client, "version:")
    assert chore["needs_version"] and chore["pick"]["where"]
    assert client.put("/api/v2/actions/done", json={"key": chore["key"], "done": True}).status == 409
    with Session(empty_db) as db:
        assert {f.label for f in db.scalar(select(Asset)).findings} == {"unknown"}
    assert confirm(client, chore["key"], "not a number").status == 422
    response = confirm(client, chore["key"], "2.4.49")
    assert response.status == 200 and response.json()["still_at_risk"]
    with Session(empty_db) as db:
        assert {f.label for f in db.scalar(select(Asset)).findings} == {"affected"}
    assert task_of(client, "update:")["pick"]["current"] == "2.4.49"
    assert not [t for t in plan(client)["tasks"] if t["key"].startswith("version:")]


def test_case5_habits_and_other_steps_keep_simple_mark_done(client, empty_db):
    sign_up(client, "A")
    simple = [t for t in plan(client)["tasks"] if t["key"].startswith(("habit:", "control:", "remote:", "vendor:"))]
    assert simple and not any(t.get("needs_version") for t in simple)
    before = expected(client)
    habit = next(t for t in simple if t["key"].startswith("habit:"))
    assert client.put("/api/v2/actions/done", json={"key": habit["key"], "done": True}).json()["ok"]
    assert expected(client) == pytest.approx(before, abs=0.01)
    remote = next(t for t in simple if t["key"].startswith("remote:"))
    assert client.put("/api/v2/actions/done", json={"key": remote["key"], "done": True}).json()["ok"]
    assert remote["key"] in {t["key"] for t in plan(client)["done"]}


def test_case6_out_of_support_upgrade_to_a_supported_version(client, empty_db):
    sign_up(client, "B")
    load_ranges(empty_db, [("CVE-2024-21762", None, "7.0.0", True, "7.0.14", False, True)], "cpe:2.3:o:fortinet:fortios")
    task = task_of(client, "upgrade:")
    assert "FortiOS" in task["task"] and task["needs_version"]
    old = confirm(client, task["key"], "7.0.17")   # newer, still the ended branch
    assert old.status == 409 and old.json()["out_of_support"] and "no longer gets security fixes" in old.json()["errors"][0]
    response = confirm(client, task["key"], "7.4.5")
    assert response.status == 200 and response.json()["safe"]
    assert status_of(empty_db, "Office firewall / VPN") != "out_of_support"
    assert not [t for t in plan(client)["tasks"] if t["key"].startswith("upgrade:")]


def test_case7_check_later_changes_nothing_and_the_picker_says_where_to_look(client, empty_db):
    web_shop(client, empty_db)
    assert "About" in task_of(client, "update:")["pick"]["where"]
    js = (ROOT / "app/web/static/js/actionplan.js").read_text()
    assert "I'll check later" in js and "pick.where" in js


def test_case8_old_ticks_without_a_version_are_open_again_with_a_note(client, empty_db):
    web_shop(client, empty_db)
    task = task_of(client, "update:")
    honest = expected(client)
    with Session(empty_db) as db:   # what fix-8 used to save: a tick and the CVEs marked fixed
        db.execute(update(Asset).values(fixed_cves=json.dumps(task["cves"])))
        actions.write_setting(db, 1, "actions:done", {task["key"]: "2026-12-20"})
        db.commit()
        recalculate_risk(db)
    assert expected(client) < honest
    migration = importlib.import_module("migrations.versions.0023_clear_unconfirmed_fixes")
    with Session(empty_db) as db:
        class Op:
            @staticmethod
            def execute(sql):
                db.execute(text(sql))
        real, migration.op = migration.op, Op
        try:
            migration.upgrade()
        finally:
            migration.op = real
        db.commit()
        recalculate_risk(db)
    assert expected(client) == pytest.approx(honest, abs=0.01)
    again = task_of(client, "update:")
    assert again["key"] == task["key"] and again["confirm_note"] == "Confirm the new version to count this fix."
    assert task["key"] not in {t["key"] for t in plan(client)["done"]}
    assert confirm(client, task["key"], "2.4.62").status == 200


@pytest.mark.parametrize("source", ["imported", "manual", "self-reported"])
def test_case9_works_for_every_way_a_system_was_added(client, empty_db, source):
    web_shop(client, empty_db)
    with Session(empty_db) as db:
        db.execute(update(asset_software).values(source=source))
        db.commit()
        recalculate_risk(db)
    assert confirm(client, task_of(client, "update:")["key"], "2.4.62").status == 200
    assert status_of(empty_db) == "checked_ok"
    assert client.get("/api/inventory/software").json()["rows"][0]["source"] == source


def test_case10_dashboard_action_plan_alerts_reports_agree(client, empty_db):
    web_shop(client, empty_db)
    add_system(client, "Shop website", "WordPress", "WordPress", "6.4.2", kind="website")
    actions._plans.clear()
    confirm(client, task_of(client, "update:")["key"], "2.4.62")
    data = plan(client)
    summary = client.get("/api/v2/summary").json()
    assert [t["key"] for t in summary["top_fixes"]] == [t["key"] for t in data["tasks"][:data["today"]]]
    assert data["tasks"] == actions.chores_after_fixes(data["tasks"])
    assert client.get("/api/v2/reports").status == 200
    assert all(a["resolved"] for a in web_alerts(client))


def test_case11_other_business_strangers_and_bad_input_are_refused(client, empty_db):
    web_shop(client, empty_db)
    key = task_of(client, "update:")["key"]
    import app.api.customer as customer_api
    from tests.fake_request import as_user
    other = customer_api.action_version(as_user(org_id=2, role="owner", user_id=99), {"key": key, "version": "2.4.62"})
    assert other.status_code == 404   # another business cannot touch this system
    for bad in ["", "x" * 65, "<script>", "2.4.62; DROP", None, 5]:
        assert confirm(client, key, bad).status == 422, bad
    assert client.get("/api/inventory/software").json()["rows"][0]["version"] == "2.4.49"
    assert confirm(Client(app), key, "2.4.62").status in (401, 403)


def test_case11_viewer_cannot_confirm_and_tries_are_rate_limited(stored_db):
    import app.api.customer as customer_api
    from fastapi import HTTPException
    from tests.fake_request import ANALYST, VIEWER
    with pytest.raises(HTTPException):
        customer_api.action_version(VIEWER, {"key": "update:x:1", "version": "1.2"})
    for _ in range(ratelimit.version_confirms.limit):
        customer_api.action_version(ANALYST, {"key": "update:x:1", "version": "1.2"})
    assert customer_api.action_version(ANALYST, {"key": "update:x:1", "version": "1.2"}).status_code == 429


def test_security_unchecked_version_is_never_counted_as_safe(client, empty_db, monkeypatch):
    """Review fix 1: no range data / an "unknown" match is NOT verified: needs Save anyway, safe=false, alerts stay."""
    web_shop(client, empty_db)
    task = task_of(client, "update:")
    from app.intel import findings, versions
    with monkeypatch.context() as patch:
        patch.setattr(findings, "ranges_by_cve", lambda db, product, main=None: {})
        response = confirm(client, task["key"], "2.4.62")
    assert response.status == 409 and response.json()["code"] == "not_verified"
    assert "CVE" not in response.json()["errors"][0]
    with monkeypatch.context() as patch:
        real = findings.judge
        unsure = versions.Match(versions.UNKNOWN, "unsure")
        patch.setattr(findings, "judge", lambda *a, **k: unsure)
        assert confirm(client, task["key"], "2.4.62").json()["code"] == "not_verified"
        patch.setattr(findings, "build_findings", findings.build_findings)
        saved = confirm(client, task["key"], "2.4.62", anyway=True).json()
    assert real is findings.judge
    assert saved["ok"] and saved["safe"] is False
    assert not all(a["resolved"] for a in web_alerts(client))


def test_security_alerts_resolve_only_weaknesses_gone_from_the_system(client, empty_db):
    """Review fix 2: a weakness still on another program of the same system keeps its alert open."""
    web_shop(client, empty_db)
    with Session(empty_db) as db:   # a second Apache install on the same system, still 2.4.49
        from app.inventory.store import get_or_create_software
        asset = db.scalar(select(Asset))
        second = get_or_create_software(db, "Apache", "Apache HTTP Server", "2.4.49")
        db.flush()
        db.execute(asset_software.insert().values(asset_id=asset.id, software_id=second.id, source="manual",
                                                  version_status="known", in_catalogue=True))
        db.commit()
        recalculate_risk(db)
    first = next(t for t in plan(client)["tasks"] if t["key"].startswith("update:"))
    assert confirm(client, first["key"], "2.4.62").status == 200
    assert not all(a["resolved"] for a in web_alerts(client))


def test_case12_later_import_with_an_older_version_brings_task_and_alert_back(client, empty_db):
    """Also review fix 3: an automatic resolution reopens when the weakness comes back."""
    from app.inventory.upload import update_asset
    web_shop(client, empty_db)
    honest = expected(client)
    confirm(client, task_of(client, "update:")["key"], "2.4.62")
    assert status_of(empty_db) == "checked_ok" and all(a["resolved"] for a in web_alerts(client))
    with Session(empty_db) as db:
        update_asset(db, 1, {"name": "Web server", "asset_type": "web server", "criticality": "critical",
                             "internet_facing": True, "owner": "", "loss": None,
                             "programs": [{"vendor": "Apache", "product": "HTTP Server", "version": "2.4.49"}]})
        db.commit()
        recalculate_risk(db)
    assert status_of(empty_db) == "problems"
    assert task_of(client, "update:")["pick"]["current"] == "2.4.49"
    assert expected(client) == pytest.approx(honest, rel=0.02)
    assert not all(a["resolved"] for a in web_alerts(client))


def test_case13_popup_is_a_labelled_modal_dialog_that_fits_a_phone():
    html = (ROOT / "app/web/index.html").read_text()
    js = (ROOT / "app/web/static/js/actionplan.js").read_text()
    css = (ROOT / "app/web/static/css/crq.css").read_text()
    assert '<dialog id="ap-version" class="dialog"' in html and 'aria-labelledby="ap-version-title"' in html
    assert "showModal()" in js and "Other version" in js and "Save this version anyway" in html
    assert "max-width:min(560px,calc(100vw - 24px))" in css
    assert "onclick" not in html


def test_case14_plain_words_without_jargon(client, empty_db):
    web_shop(client, empty_db)
    key = task_of(client, "update:")["key"]
    words = confirm(client, key, "2.4.55").json()["errors"][0] + confirm(client, key, "2.4.49").json()["errors"][0]
    assert "CVE" not in words and "Still at risk" in words
    html = (ROOT / "app/web/index.html").read_text()
    start = html.index('<dialog id="ap-version"')
    assert "CVE" not in html[start:html.index("</dialog>", start)]


@pytest.mark.parametrize("version", ["1:10.5.8-1", "99:2.4.50"])
def test_security_epoch_versions_are_refused_and_never_safe(client, empty_db, version):
    """Review fix 4: the gate and the matcher read ONE version; an epoch outside a distro version is refused."""
    web_shop(client, empty_db)
    key = task_of(client, "update:")["key"]
    response = confirm(client, key, version)
    assert response.status == 422 and response.json()["code"] == "bad_version"
    assert confirm(client, key, version, anyway=True).status == 422
    assert client.get("/api/inventory/software").json()["rows"][0]["version"] == "2.4.49"
