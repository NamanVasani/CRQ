"""S8-T2: alerts by Telegram and e-mail. Each user chooses their channel; each alert is sent once per
channel (re-running sends nothing new); failures retry a few times; keys come only from .env and never
appear in answers, errors or the database. Telegram and Brevo are never reached: post_json is replaced.
"""
import json
import re
import subprocess

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.services.alerts as alerts
import app.services.delivery as delivery
import app.services.refresh as refresh
from app.config import ROOT
from app.db.models import AlertDelivery, Membership
from app.main import app
from tests.asgi_client import Client

TOKEN = "123456789:AAFakeTokenForTestsOnly_abcdefghijklmn"
BREVO_KEY = "xkeysib-fake-key-for-tests-only"
LOG4SHELL = "CVE-2021-44228"


class FakeServices:
    """Stands in for Telegram and Brevo: records each call; can fail on purpose."""
    def __init__(self, chat_text=None):
        self.calls, self.fail, self.chat_text = [], 0, chat_text

    def __call__(self, url, payload, headers=None):
        self.calls.append((url, payload, headers))
        if self.fail:
            self.fail -= 1
            raise OSError(f"connection refused for {url}")
        if url.endswith("/getMe"):
            return {"ok": True, "result": {"username": "crq_test_bot"}}
        if url.endswith("/getUpdates"):
            return {"ok": True, "result": [{"update_id": 1, "message": {"text": self.chat_text or "hello", "chat": {"id": 987654}}}]}
        return {"ok": True, "result": {}} if "telegram" in url else {"messageId": "x"}

    def sent(self):
        return [(url, payload) for url, payload, _ in self.calls if url.endswith("/sendMessage") or "brevo" in url]


@pytest.fixture
def services(monkeypatch):
    fake = FakeServices()
    monkeypatch.setattr(delivery, "post_json", fake)
    monkeypatch.setenv("CRQ_TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("CRQ_BREVO_API_KEY", BREVO_KEY)
    monkeypatch.setenv("CRQ_BREVO_SENDER", "alerts@example.in")
    return fake


@pytest.fixture
def owner(stored_db):
    client = Client(app)
    assert client.signup("boss@example.in", "correct horse battery").status == 201   # first account: org 1 owner
    return client


def new_kev_alert():
    alerts.run_kev_alerts({"CVE-2014-0160": "2022-05-04"})
    return alerts.run_kev_alerts({"CVE-2014-0160": "2022-05-04", LOG4SHELL: "2026-11-29"})["alerts"]


def test_delivery_each_alert_is_sent_once_and_rerunning_sends_nothing(owner, services):
    assert owner.put("/api/alerts/channels/email").status == 200
    assert len(new_kev_alert()) == 1
    assert delivery.deliver_pending() == {"sent": 1, "failed": 0, "not_set_up": 0, "errors": []}
    for _ in range(3):
        assert delivery.deliver_pending()["sent"] == 0
    assert refresh.step_send() == []                 # the daily job's "send" step: nothing new either
    [(url, payload)] = services.sent()
    assert url == delivery.BREVO_URL and payload["to"] == [{"email": "boss@example.in"}]
    assert owner.get("/api/alerts").json()["alerts"][0]["messages_sent"] == 1


def test_delivery_message_carries_only_the_minimum(owner, services):
    owner.put("/api/alerts/channels/email")
    new_kev_alert()
    delivery.deliver_pending()
    [(_, payload)] = services.sent()
    body = payload["subject"] + payload["textContent"]
    assert LOG4SHELL in body and "Logistics Customer Portal" in body and "http://127.0.0.1:8002/#kev-alerts" in body
    assert "₹" not in body and "2.14.1" not in body and "Log4j" not in body   # no money, no versions, no report


def test_delivery_telegram_is_linked_with_a_one_time_code(owner, services):
    answer = owner.post("/api/alerts/channels/telegram/link").json()
    assert answer["bot"] == "crq_test_bot" and answer["message"] == f"/start {answer['code']}"
    assert owner.post("/api/alerts/channels/telegram/link/check", json={"code": answer["code"]}).json()["linked"] is False
    services.chat_text = f"/start {answer['code']}"
    linked = owner.post("/api/alerts/channels/telegram/link/check", json={"code": answer["code"]}).json()
    assert linked["linked"] and linked["channels"]["telegram"]["destination"] == "987654"
    assert owner.post("/api/alerts/channels/telegram/link/check", json={"code": answer["code"]}).status == 409   # used up
    assert owner.post("/api/alerts/channels/telegram/link/check", json={"code": "guessed1"}).status == 409
    new_kev_alert()
    assert delivery.deliver_pending()["sent"] == 1
    [(url, payload)] = services.sent()
    assert url.endswith("/sendMessage") and payload["chat_id"] == "987654" and LOG4SHELL in payload["text"]


def test_delivery_a_failed_send_is_retried_then_given_up(owner, services):
    owner.put("/api/alerts/channels/email")
    new_kev_alert()
    services.fail = 99
    for attempt in range(delivery.MAX_ATTEMPTS):
        assert delivery.deliver_pending()["failed"] == 1
    assert delivery.deliver_pending() == {"sent": 0, "failed": 0, "not_set_up": 0, "errors": []}   # gives up
    assert len(services.calls) == delivery.MAX_ATTEMPTS


def test_delivery_fails_once_then_is_sent_exactly_once(owner, services):
    owner.put("/api/alerts/channels/email")
    new_kev_alert()
    services.fail = 1
    assert delivery.deliver_pending()["failed"] == 1
    assert delivery.deliver_pending()["sent"] == 1
    assert delivery.deliver_pending()["sent"] == 0
    assert len(services.sent()) == 2   # one failed try + one success


def test_delivery_waits_until_the_key_is_in_env(owner, services, monkeypatch):
    owner.put("/api/alerts/channels/email")
    monkeypatch.delenv("CRQ_BREVO_API_KEY")
    new_kev_alert()
    result = delivery.deliver_pending()
    assert result["sent"] == 0 and result["not_set_up"] == 1 and "not in .env" in result["errors"][0]
    assert owner.get("/api/alerts/channels").json()["ready"] == {"telegram": True, "email": False}
    monkeypatch.setenv("CRQ_BREVO_API_KEY", BREVO_KEY)
    assert delivery.deliver_pending()["sent"] == 1


def test_delivery_keys_never_leak_into_answers_errors_or_the_database(owner, services, stored_db):
    owner.put("/api/alerts/channels/email")
    owner.post("/api/alerts/channels/telegram/link")
    new_kev_alert()
    services.fail = 1
    with pytest.raises(delivery.DeliveryError) as problem:
        delivery.send_telegram("1", "x")
    assert TOKEN not in str(problem.value) and "***" in str(problem.value)
    delivery.deliver_pending()
    pages = [owner.get(path).body.decode() for path in ("/api/alerts", "/api/alerts/channels", "/api/audit")]
    with stored_db.connect() as conn:
        for table in ("alert_channels", "alert_deliveries", "alerts", "audit_log"):
            pages.append(json.dumps([list(map(str, row)) for row in conn.execute(text(f"SELECT * FROM {table}"))]))
    for page in pages:
        assert TOKEN not in page and BREVO_KEY not in page


def test_delivery_only_alerts_after_the_channel_was_chosen(owner, services):
    new_kev_alert()                                   # before the user chose a channel
    owner.put("/api/alerts/channels/email")
    assert delivery.deliver_pending()["sent"] == 0   # no flood of old alerts


def test_delivery_follows_the_org_and_its_members(owner, services, stored_db):
    owner.put("/api/alerts/channels/email")
    from tests.test_kev_diff import add_asset
    add_asset(stored_db, 2, "B-1", "Apache Log4j", "2.14.0", [LOG4SHELL])
    new_kev_alert()                                   # org 1 and org 2 each get an alert
    assert delivery.deliver_pending()["sent"] == 1   # only org 1's reaches org 1's member
    with stored_db.begin() as conn:
        conn.execute(text("INSERT INTO alerts (org_id, kind, cve_id, title, detail, created_at) "
                          "VALUES (1, 'kev', 'CVE-2099-0001', 't', '{\"assets\": []}', '2999-01-01')"))
    with Session(stored_db) as db:
        db.execute(delete(Membership))                # the person left the organisation
        db.commit()
    assert delivery.deliver_pending()["sent"] == 0


def test_delivery_test_message_rate_limit_and_audit(owner, services):
    assert owner.post("/api/alerts/channels/email/test").status == 404   # set it up first
    owner.put("/api/alerts/channels/email")
    for _ in range(5):
        assert owner.post("/api/alerts/channels/email/test").status == 200
    assert owner.post("/api/alerts/channels/email/test").status == 429
    assert "test message" in services.sent()[0][1]["textContent"]
    assert owner.delete("/api/alerts/channels/email").status == 200
    assert owner.delete("/api/alerts/channels/email").status == 404
    actions = [e["action"] for e in owner.get("/api/audit").json()["entries"]]
    assert actions[:7] == ["alert.channel_remove", *["alert.channel_test"] * 5, "alert.channel_set"]


def test_delivery_viewer_chooses_their_own_channel_only(owner, services):
    code = owner.post("/api/orgs/current/invites", json={"role": "viewer"}).json()["code"]
    viewer = Client(app)
    assert viewer.post("/api/auth/signup", json={"email": "auditor@example.in", "password": "auditor password", "invite": code}).status == 201
    assert viewer.put("/api/alerts/channels/email").status == 200
    assert owner.get("/api/alerts/channels").json()["channels"] == {}          # the owner's own list is untouched
    assert viewer.get("/api/alerts/channels").json()["channels"]["email"]["destination"] == "auditor@example.in"


def test_delivery_database_refuses_a_second_delivery_row(owner, services, stored_db):
    owner.put("/api/alerts/channels/email")
    new_kev_alert()
    delivery.deliver_pending()
    with Session(stored_db) as db:
        row = db.scalars(select(AlertDelivery)).one()
        db.add(AlertDelivery(alert_id=row.alert_id, channel_id=row.channel_id, status="sending", attempts=1, last_try_at="now"))
        with pytest.raises(IntegrityError):
            db.commit()


def test_delivery_no_tokens_or_keys_in_git():
    """Telegram bot tokens look like 123456789:AA…; Brevo keys start with xkeysib-. None may be committed."""
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert ".env" not in files
    token = re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}|xkeysib-[a-f0-9]{20,}")
    for name in files:
        path = ROOT / name
        if path.suffix in (".py", ".md", ".txt", ".json", ".ini", ".js", ".html", ".css", ".csv", ".example") and path.is_file():
            found = [hit for hit in token.findall(path.read_text(errors="ignore")) if "Fake" not in hit and "fake" not in hit]
            assert not found, f"{name} contains what looks like a real token or key"


def test_delivery_cli_send_reports_counts(owner, services, capsys):
    owner.put("/api/alerts/channels/email")
    new_kev_alert()
    assert delivery.main(["send"]) == 0
    assert delivery.main(["send"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("sent 1,") and out[1].startswith("sent 0,")
    assert delivery.main([]) == 2
