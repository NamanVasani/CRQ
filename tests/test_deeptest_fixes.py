"""Deep test (Dec 2026): one priority list everywhere, an empty account shows ₹0, chores never outrank fixes,
fix steps name the safe version, and the Action Plan is cached."""
import time
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.customer import actions, business, summary


def test_dashboard_top_three_is_the_action_plans_today(stored_db):
    with Session(stored_db) as db:
        data = summary.summary(db, 1)
        plan = actions.action_plan(db, 1)
    keys = [t["key"] for t in plan["tasks"][:plan["today"]]]
    assert [t["key"] for t in data["top_fixes"]] == keys == plan["top"]["keys"] and len(keys) == 3
    assert data["quickest_fix"]["key"] == keys[0]   # "Do this first" = Today's first
    assert 0 <= data["top_after"] <= data["expected_loss"]
    assert data["top_after"] == round(max(0.0, data["expected_loss"] - plan["top"]["saved"]), 2)


def test_empty_account_shows_no_risk_and_no_savings(stored_db):
    with Session(stored_db) as db:
        data = summary.summary(db, 999)
        plan = actions.action_plan(db, 999)
    assert data["expected_loss"] == 0 and not data["has_assets"] and data["bad_year"]["amount"] == 0
    assert plan["tasks"] and all(t["saved_inr"] == 0 for t in plan["tasks"]) and plan["top"]["saved"] == 0


def test_chores_never_outrank_real_fixes():
    fix = {"key": "update:A:1", "task": "Update X", "cost_inr": 5000, "saved_inr": 10, "epss_max": 0.01}
    chore = {"key": "version:A:2", "task": "Find which version of Y you have", "cost_inr": 0, "saved_inr": 99_999}
    habit = {"key": "control:patching", "task": "Switch on automatic updates", "cost_inr": 0, "saved_inr": 50}
    kev = {"key": "update:B:1", "task": "Update Z", "cost_inr": 5000, "saved_inr": 1, "kev": 1, "epss_max": 0.9}
    likely = {"key": "update:C:1", "task": "Update W", "cost_inr": 5000, "saved_inr": 1, "epss_max": 0.5}
    ordered = sorted([chore, habit, fix, likely, kev], key=actions.rank)
    assert [t["key"] for t in ordered] == ["update:B:1", "update:C:1", "control:patching", "update:A:1", "version:A:2"]


def test_fix_steps_name_the_safe_version_and_no_doubled_vendor():
    findings = [SimpleNamespace(reason="10.1.34 is inside from 10.1.0 (including) up to 10.1.35 (excluding)"),
                SimpleNamespace(reason="10.1.34 is inside from 10.1.0 (including) up to 10.1.40 (excluding)"),
                SimpleNamespace(reason="no range")]
    assert actions.safe_version(findings) == "10.1.40 or newer"
    assert actions.safe_version([SimpleNamespace(reason="6.4.2 is inside up to 9.0.4 (including)")]) == "newer than 9.0.4"
    assert actions.safe_version([]) is None
    assert actions.product_words(SimpleNamespace(vendor="Apache", product="Apache HTTP Server")) == "Apache HTTP Server"
    assert actions.product_words(SimpleNamespace(vendor="Apache", product="Tomcat")) == "Apache Tomcat"
    steps = actions._steps_update({"software": "Apache Apache HTTP Server"}, SimpleNamespace(name="Web"), "2.4.66 or newer",
                                  "Apache HTTP Server")
    assert "Apache Apache" not in steps[0] and "2.4.66 or newer" in steps[0]


def test_action_plan_is_cached_until_something_changes(stored_db):
    with Session(stored_db) as db:
        first = actions.action_plan(db, 1)
        start = time.perf_counter()
        assert actions.action_plan(db, 1) == first
    assert time.perf_counter() - start < 2


def test_default_sizes_follow_a_new_turnover():
    asset = SimpleNamespace(criticality_tier="critical", **business.default_range("critical"))
    assert business.is_default_loss(asset) and not business.is_default_loss(asset, "under_40l")
    own = SimpleNamespace(criticality_tier="critical", loss_low_inr=1.0, loss_likely_inr=2.0, loss_high_inr=3.0)
    assert not business.is_default_loss(own)


def test_every_actively_attacked_system_gets_one_act_today_alert(stored_db):
    from sqlalchemy import select

    from app.db.models import Alert, Asset, CVEIntel, asset_cve_labels
    from app.services import assessment
    with Session(stored_db) as db:
        cves = sorted({cve for a in db.scalars(select(Asset).where(Asset.org_id == 1)) for cve in asset_cve_labels(a)})
        attacked, dos = cves[0], cves[1]
        db.get(CVEIntel, attacked).kev = True
        row = db.get(CVEIntel, dos)
        row.kev, row.dos_only = True, True
        db.commit()
        assessment.recalculate_risk(db)
        assessment.recalculate_risk(db)   # twice: still one alert
        alerts = db.scalars(select(Alert).where(Alert.org_id == 1)).all()
    assert [a.cve_id for a in alerts] == [attacked]   # one, and none for the DoS-only flaw
    from app.customer.alerts import urgency
    assert urgency(alerts[0].created_at) == "Urgent"


def test_uploading_the_same_names_again_can_update_them(stored_db):
    from app.api import inventory as inventory_api
    from tests.fake_request import OWNER
    from tests.test_csv1_upload import OWNER_FILE, data, org_assets, start, wait
    first = wait(start(OWNER_FILE.read_bytes())[1]["id"])
    assert data(inventory_api.upload_save(OWNER, first["id"], {}))[0] == 202
    assert wait(first["id"], ("done", "error"))["state"] == "done"
    again = wait(start(OWNER_FILE.read_bytes())[1]["id"])
    assert again["preview"]["totals"]["existing"] == 50 and all(s["existing"] for s in again["preview"]["systems"])
    status, _ = data(inventory_api.upload_save(OWNER, again["id"], {"update_existing": True, "version_for": "app"}))
    done = wait(again["id"], ("done", "error"))
    assert status == 202 and done["state"] == "done", done
    assert done["result"]["updated_systems"] == 50 and done["result"]["saved_systems"] == 0
    assets = org_assets(stored_db)
    assert len(assets) == 11 + 50   # no duplicates
    assert ("Apache HTTP Server", None) in assets["WordPress - Web Asset 01"][3]   # the version now went to the app


def test_windows_builds_and_new_end_of_life_rules():
    from app.intel import eol   # Tomcat 9 ends on 31 March 2027
    def name(product, version):
        found = eol.software_eol("", product, version)
        return found and (found["name"], found["state"])
    assert name("Windows", "10.0.22631") == ("Windows 11 23H2 (Home/Pro)", "ended")   # not "Windows 10 ended"
    assert name("Windows", "10.0.19045") == ("Windows 10", "ended")
    assert name("Windows 11", "10.0.22631")[0].startswith("Windows 11 23H2")
    assert name("nginx", "1.24.0") == ("nginx 1.24", "ended") and name("Apache HTTP Server", "2.2.34")[1] == "ended"
    assert name("Apache HTTP Server", "2.4.66") is None and name("Tomcat", "8.5.99")[1] == "ended"
    assert name("Tomcat", "9.0.98") in (("Apache Tomcat 9.0", "ends_soon"), ("Apache Tomcat 9.0", "ended")) and name("PHP", "8.3.1")[1] in ("supported", "ends_soon")
    rules = {(r["entry"], r.get("cycle")): r for r in eol.rules()}
    assert rules[("fortinet-fortios", "6.4")]["eol"] == "2024-09-30" and rules[("fortinet-fortios", "7.0")]["eol"] == "2025-09-30"
    assert all(r["source"].startswith("https://") and not r.get("estimate") for k, r in rules.items()
               if k[0] in ("f5-nginx", "apache-tomcat", "apache-apache-http-server"))
