"""S8-T1: the daily KEV diff. A new KEV entry that matches an org's findings gives exactly ONE alert
for that org; re-running gives none; other orgs see nothing; unknown alerts, not_affected doesn't.

The demo data (org 1) lists CVE-2021-44228 (Log4Shell) by hand on the Logistics Customer Portal.
No internet: the KEV list is given directly or written into the temporary feed cache.
"""
import json

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.api.alerts as alerts_api
import app.services.alerts as alerts
import app.services.refresh as refresh
from app.clock import utcnow
from app.db.models import Alert, Asset, Finding, KevEntry, Software
from app.intel import adapters
from app.main import app
from tests.asgi_client import Client
from tests.fake_request import OWNER, VIEWER, as_user

OLD = {"CVE-2014-0160": "2022-05-04", "CVE-2017-0144": "2022-02-10"}
LOG4SHELL = "CVE-2021-44228"


def kev(*extra):
    return {**OLD, **{cve: "2026-11-29" for cve in extra}}


def alert_rows(engine):
    with Session(engine) as db:
        return [(a.org_id, a.cve_id) for a in db.scalars(select(Alert).order_by(Alert.id))]


def add_asset(engine, org_id, asset_id, product, version, cves=()):
    with Session(engine) as db:
        software = Software(vendor="", product=product, version=version, known_cves=json.dumps(list(cves)))
        db.add(Asset(id=asset_id, name=f"{asset_id} server", asset_type="server", criticality_tier="high",
                     internet_facing=True, org_id=org_id, software=[software]))
        db.commit()


def test_kev_diff_first_run_is_a_baseline_without_alerts(stored_db):
    result = alerts.run_kev_alerts(kev(LOG4SHELL))
    assert result["baseline"] and result["new_kev"] == [] and result["alerts"] == []
    assert alert_rows(stored_db) == []
    with Session(stored_db) as db:
        assert db.scalar(select(func.count()).select_from(KevEntry)) == 3   # remembered for tomorrow's diff


def test_kev_diff_new_entry_gives_exactly_one_alert(stored_db):
    alerts.run_kev_alerts(kev())                    # yesterday
    result = alerts.run_kev_alerts(kev(LOG4SHELL))  # today: Log4Shell is newly listed
    assert result["new_kev"] == [LOG4SHELL] and len(result["alerts"]) == 1
    assert alert_rows(stored_db) == [(1, LOG4SHELL)]
    [shown] = alerts_api.alerts(OWNER)["alerts"]
    assert shown["cve_id"] == LOG4SHELL and shown["date_added"] == "2026-11-29"
    assert shown["assets"] == [{"id": "EIS-WEB-01", "name": "Logistics Customer Portal", "software": ["Apache Log4j 2.14.1"],
                                "label": "hand-typed", "label_text": "listed by you"}]
    # re-running (same day, next day, or a second job) never adds a second alert
    for _ in range(3):
        assert alerts.run_kev_alerts(kev(LOG4SHELL))["alerts"] == []
    assert alert_rows(stored_db) == [(1, LOG4SHELL)]


def test_kev_diff_new_entry_matching_nothing_gives_no_alert(stored_db):
    alerts.run_kev_alerts(kev())
    result = alerts.run_kev_alerts(kev("CVE-2099-0001"))
    assert result["new_kev"] == ["CVE-2099-0001"] and result["alerts"] == []
    assert alert_rows(stored_db) == []


def test_kev_diff_each_org_gets_its_own_alert_and_sees_only_its_own(stored_db):
    add_asset(stored_db, 2, "B-1", "Apache Log4j", "2.14.0", [LOG4SHELL])
    add_asset(stored_db, 3, "C-1", "NGINX", "1.25.3")
    alerts.run_kev_alerts(kev())
    alerts.run_kev_alerts(kev(LOG4SHELL))
    assert alert_rows(stored_db) == [(1, LOG4SHELL), (2, LOG4SHELL)]   # one each, never shared
    org2 = alerts_api.alerts(as_user(org_id=2))["alerts"]
    assert [a["name"] for a in org2[0]["assets"]] == ["B-1 server"]   # org 1's asset is not shown to org 2
    assert alerts_api.alerts(as_user(org_id=3))["alerts"] == []
    assert len(alerts_api.alerts(VIEWER)["alerts"]) == 1             # a viewer may read alerts


def test_kev_diff_unknown_version_alerts_but_not_affected_does_not(stored_db):
    """Findings decide when CRQ has checked the software: "unknown" alerts (never treated as safe),
    "not_affected" doesn't."""
    add_asset(stored_db, 1, "U-1", "Apache Log4j", None)
    add_asset(stored_db, 1, "N-1", "Apache Log4j", "2.17.1")
    with Session(stored_db) as db:
        for asset_id, label in (("U-1", "unknown"), ("N-1", "not_affected")):
            asset = db.get(Asset, asset_id)
            db.add(Finding(asset_id=asset_id, software_id=asset.software[0].id, cve_id="CVE-2021-45046", label=label,
                           reason="test", version=asset.software[0].version, product="cpe:2.3:a:apache:log4j",
                           name_match="test", ranges="[]", source="nvd", data_date=None, created_at=utcnow()))
        db.commit()
    alerts.run_kev_alerts(kev())
    alerts.run_kev_alerts(kev("CVE-2021-45046"))
    [alert] = alerts_api.alerts(OWNER)["alerts"]
    assert [(a["id"], a["label"], a["label_text"]) for a in alert["assets"]] == [("U-1", "unknown", "version unknown: please check")]


def test_kev_diff_checked_findings_drive_the_match(log4shell_ranges):
    """With NVD ranges loaded, Log4j 2.14.1 is "affected" by the newly listed CVE (from findings)."""
    alerts.run_kev_alerts(kev())
    alerts.run_kev_alerts(kev(LOG4SHELL))
    [alert] = alerts_api.alerts(OWNER)["alerts"]
    assert alert["assets"][0]["label"] == "affected" and alert["assets"][0]["id"] == "EIS-WEB-01"


@pytest.fixture
def log4shell_ranges(stored_db):
    from pathlib import Path
    import app.services.assessment as assessment
    from app.intel.ranges import load_nvd
    fixture = Path(__file__).parent / "fixtures" / "feeds" / "nvd_log4shell.json"
    with Session(stored_db) as db:
        load_nvd(db, json.loads(fixture.read_text()))
        db.commit()
        assessment.recalculate_risk(db)
    return stored_db


def test_kev_diff_alert_is_in_the_org_audit_log(stored_db):
    import app.api.audit as audit_api
    alerts.run_kev_alerts(kev())
    alerts.run_kev_alerts(kev(LOG4SHELL))
    [entry] = audit_api.audit_log(OWNER)["entries"]
    assert (entry["action"], entry["target"], entry["user"]) == ("alert.create", LOG4SHELL, "CRQ (automatic daily check)")
    assert entry["detail"]["assets"] == ["Logistics Customer Portal"]
    assert audit_api.audit_log(as_user(org_id=2))["entries"] == []


def test_kev_diff_database_refuses_a_second_alert(stored_db):
    with Session(stored_db) as db:
        for _ in range(2):
            db.add(Alert(org_id=1, kind="kev", cve_id=LOG4SHELL, title="t", detail="{}", created_at=utcnow()))
        with pytest.raises(IntegrityError):
            db.commit()


def test_kev_diff_runs_in_the_daily_job_from_the_saved_kev_list(stored_db, monkeypatch):
    """The job's "alerts" step reads the KEV list the "scores" step saved (no second download)."""
    def save_kev(entries):
        data = {"dateReleased": "2026-11-29", "vulnerabilities": [{"cveID": c, "dateAdded": d} for c, d in entries.items()]}
        adapters.write_cache(adapters.FeedResult(data, "kev", utcnow(), "2026-11-29"), "catalog")
    monkeypatch.setattr(refresh, "STEPS", [("alerts", refresh.step_alerts)])
    assert refresh.refresh_now("schedule") == ["alerts: no KEV list downloaded yet, so nothing to compare"]
    save_kev(kev())
    assert refresh.refresh_now("schedule") == []
    save_kev(kev(LOG4SHELL))
    for _ in range(2):
        assert refresh.refresh_now("schedule") == []
    assert alert_rows(stored_db) == [(1, LOG4SHELL)]
    assert [name for name, _ in refresh.STEPS] == ["alerts"]


def test_kev_diff_alerts_step_runs_after_the_scores_in_the_job():
    assert [name for name, _ in refresh.STEPS] == ["ranges", "advisories", "scores", "alerts", "certin", "send"]   # send: S8-T2


def test_kev_diff_alerts_api_through_the_app(stored_db):
    alerts.run_kev_alerts(kev())
    alerts.run_kev_alerts(kev(LOG4SHELL))
    assert Client(app).get("/api/alerts").status == 401   # log in first
    owner = Client(app)
    assert owner.signup("boss@example.in", "correct horse battery").status == 201
    assert [a["cve_id"] for a in owner.get("/api/alerts").json()["alerts"]] == [LOG4SHELL]
    assert owner.post("/api/alerts", json={}).status in (403, 405)   # read only
    with stored_db.begin() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM alerts")).scalar() == 1
