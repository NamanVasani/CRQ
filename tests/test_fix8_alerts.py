"""fix-8 finding 1: ONE alert per system (and kind), never one per CVE; the title keeps the whole version."""
import pytest
from sqlalchemy.orm import Session

from app.customer.alerts import plain_alerts
from app.main import app
from app.services import alerts as kev_alerts
from tests.asgi_client import Client
from tests.test_fix_m2 import sign_up

MAC = {"id": "A-mac", "name": "Apple macOS", "software": ["macOS 10.14"], "label": "affected"}
WEB = {"id": "A-web", "name": "Web server", "software": ["Apache HTTP Server 2.4.49"], "label": "affected"}


def kev(db_engine, org_id, cves, asset, now=None):
    from datetime import datetime, timezone   # "Urgent" = made in the last 7 days
    now = now or datetime.now(timezone.utc).isoformat()
    with Session(db_engine) as db:
        made = kev_alerts.create_alerts(db, {org_id: {cve: [asset] for cve in cves}}, {cve: "2026-12-16" for cve in cves}, now)
        db.commit()
        return len(made)


@pytest.fixture
def client(empty_db):
    return Client(app)


def test_case1_ten_kev_cves_on_one_system_make_one_alert_with_the_full_version(empty_db):
    from datetime import datetime, timezone   # "Urgent" = from the last 7 days, so the alert is made today
    kev(empty_db, 1, [f"CVE-2024-{n:04d}" for n in range(10)], MAC, now=datetime.now(timezone.utc).isoformat())
    [alert] = plain_alerts(1)
    assert alert["title"] == "Update macOS 10.14 on Apple macOS: attackers are using 10 of its known problems"
    assert "10.14" in alert["title"] and len(alert["cve_ids"]) == 10 and alert["urgency"] == "Urgent"


def test_case2_a_new_kev_cve_on_an_alerted_system_updates_that_alert(empty_db):
    kev(empty_db, 1, ["CVE-2024-0001"], MAC, now="2026-12-17T00:00:00+00:00")
    [before] = plain_alerts(1)
    assert before["title"].endswith("attackers are using a known problem in it")
    kev(empty_db, 1, ["CVE-2024-0002"], MAC, now="2026-12-18T00:00:00+00:00")
    [after] = plain_alerts(1)
    assert after["id"] == before["id"] and after["cve_ids"] == ["CVE-2024-0001", "CVE-2024-0002"]
    assert after["title"].endswith("2 of its known problems") and after["date"] == "2026-12-18"


def test_case3_dismiss_hides_the_grouped_alert_and_other_systems_still_alert(client, empty_db):
    sign_up(client, "A", with_systems=False)
    kev(empty_db, 1, ["CVE-2024-0001", "CVE-2024-0002"], MAC)
    [alert] = client.get("/api/v2/alerts").json()["alerts"]
    assert client.put("/api/v2/alerts/resolved", json={"id": alert["id"], "resolved": True}).status == 200
    data = client.get("/api/v2/alerts").json()
    assert data["alerts"][0]["resolved"] is True and data["new"] == 0
    kev(empty_db, 1, ["CVE-2024-0003"], WEB)   # a new problem on ANOTHER system: its own alert
    data = client.get("/api/v2/alerts").json()
    shown = {a["things"][0]: a["resolved"] for a in data["alerts"]}
    assert shown == {"Apple macOS": True, "Web server": False} and data["new"] == 1
    kev(empty_db, 1, ["CVE-2024-0004"], MAC)   # a new weakness on the dismissed system brings its alert back, updated
    mac = next(a for a in client.get("/api/v2/alerts").json()["alerts"] if a["things"] == ["Apple macOS"])
    assert mac["resolved"] is False and len(mac["cve_ids"]) == 3 and mac["id"] == alert["id"]
    assert client.put("/api/v2/alerts/resolved", json={"id": mac["id"], "resolved": False}).status == 200


def test_old_per_cve_dismissals_still_count(client, empty_db):
    """A dismissal saved before fix-8 (a plain alert row id) still hides that weakness."""
    from app.risk.settings import write_setting
    sign_up(client, "A", with_systems=False)
    kev(empty_db, 1, ["CVE-2024-0001"], MAC)
    with Session(empty_db) as db:
        write_setting(db, 1, "alerts:resolved", [1])
        db.commit()
    assert client.get("/api/v2/alerts").json()["alerts"][0]["resolved"] is True


def test_case12_grouped_alerts_stay_inside_their_organisation(client, empty_db):
    sign_up(client, "A", with_systems=False)
    kev(empty_db, 2, ["CVE-2024-0001", "CVE-2024-0002"], MAC)   # another business's Mac
    assert client.get("/api/v2/alerts").json()["alerts"] == []
    [other] = plain_alerts(2)
    assert client.put("/api/v2/alerts/resolved", json={"id": other["id"], "resolved": True}).status == 404
    assert plain_alerts(1) == []


def test_one_cve_on_two_systems_gives_each_system_its_own_alert(empty_db):
    with Session(empty_db) as db:
        kev_alerts.create_alerts(db, {1: {"CVE-2024-0009": [MAC, WEB]}}, {"CVE-2024-0009": ""}, "2026-12-17T00:00:00+00:00")
        db.commit()
    assert sorted(a["things"][0] for a in plain_alerts(1)) == ["Apple macOS", "Web server"]


def test_the_alerts_page_never_cuts_a_title_at_a_dot():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app" / "web"
    for name in ("alerts.js", "dashboard.js"):
        assert "split('.')" not in (root / "static" / "js" / name).read_text()
    alerts_page = (root / "index.html").read_text().split('id="page-alerts"')[1].split("</section>")[0]
    assert "CERT-In" in alerts_page and "CISA" in alerts_page   # the sources are named once, where the alerts are
