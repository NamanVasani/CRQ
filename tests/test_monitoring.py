"""S9-T4: optional Sentry error reports. Off unless SENTRY_DSN is set; never personal data (e-mails, IPs,
cookies, request bodies, code variables). Tests use a fake transport: nothing ever leaves this computer."""
import copy
import json
import logging
import os
import subprocess
import sys

import pytest
import sentry_sdk
from fastapi import FastAPI, Request
from sentry_sdk.transport import Transport

from app import monitoring
from app.config import ROOT
from tests.asgi_client import Client

FAKE_DSN = "https://publickey@o0.ingest.example.invalid/1"   # .invalid: can never be reached
EMAIL, IP, COOKIE, PASSWORD, SECRET_VAR = "owner@example.com", "203.0.113.9", "cookie-value-123", "hunter2-password", "var-secret-77"


class FakeTransport(Transport):
    """Keeps what would have been sent, in memory."""
    sent = []

    def capture_envelope(self, envelope):
        FakeTransport.sent.append(envelope)


def sent_events():
    events = []
    for envelope in FakeTransport.sent:
        for item in envelope.items:
            event = item.get_event()
            if event is not None:
                events.append(event)
    return events


def sent_bytes():
    return b"".join(envelope.serialize() for envelope in FakeTransport.sent)


@pytest.fixture
def sentry_on(monkeypatch, tmp_path):
    FakeTransport.sent = []
    monkeypatch.setenv("SENTRY_DSN", FAKE_DSN)
    assert monitoring.init_error_reporting(transport=FakeTransport) is True
    yield
    sentry_sdk.flush(timeout=2)
    sentry_sdk.get_client().close()
    sentry_sdk.get_global_scope().set_client(None)
    FakeTransport.sent = []


def test_monitoring_is_off_without_a_dsn(monkeypatch):
    called = []
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: called.append(kw))
    assert monitoring.init_error_reporting() is False and called == []
    assert monitoring.main(["--test"]) == 1


def test_monitoring_dsn_can_come_from_dot_env(monkeypatch, tmp_path):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    (tmp_path / "test.env").write_text(f"SENTRY_DSN={FAKE_DSN}\n")
    monkeypatch.setenv("CRQ_ENV_FILE", str(tmp_path / "test.env"))
    assert monitoring.dsn() == FAKE_DSN


def test_monitoring_a_broken_dsn_never_stops_crq(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "not a dsn")
    assert monitoring.init_error_reporting(transport=FakeTransport) is False
    sentry_sdk.get_global_scope().set_client(None)


def test_monitoring_sdk_collects_nothing_about_people():
    chosen = monitoring.options(FAKE_DSN)
    collect = chosen["data_collection"]
    assert collect["user_info"] is False and collect["http_bodies"] == [] and collect["stack_frame_variables"] is False
    assert collect["cookies"] == {"mode": "off"} and collect["url_query_params"] == {"mode": "off"}
    assert collect["http_headers"] == {"request": {"mode": "off"}}
    assert collect["database_query_data"] is False and collect["gen_ai"] == {"inputs": False, "outputs": False}
    assert chosen["server_name"] == "crq" and chosen["traces_sample_rate"] is None
    assert chosen["before_send"] is monitoring.scrub and chosen["before_breadcrumb"] is monitoring.scrub_breadcrumb
    assert "send_default_pii" not in chosen


def test_monitoring_scrub_removes_personal_data():
    event = {
        "user": {"email": EMAIL, "ip_address": IP}, "server_name": "Namans-MacBook",
        "request": {"method": "POST", "url": f"http://127.0.0.1:8002/api/auth/login?email={EMAIL}",
                    "cookies": {"crq_session": COOKIE}, "data": {"password": PASSWORD},
                    "headers": {"Cookie": f"crq_session={COOKIE}", "X-Forwarded-For": IP, "User-Agent": "Firefox"},
                    "env": {"REMOTE_ADDR": IP}, "query_string": f"email={EMAIL}"},
        "exception": {"values": [{"type": "ValueError", "value": f"bad login for {EMAIL} from {IP} and 2001:db8::1:2:3",
                                  "stacktrace": {"frames": [{"function": "login", "vars": {"password": PASSWORD},
                                                             "context_line": f"    email = '{EMAIL}'"}]}}]},
        "logentry": {"message": "login failed for %s", "params": [EMAIL], "formatted": f"login failed for {EMAIL}"},
        "breadcrumbs": {"values": [{"message": f"sent alert to {EMAIL}", "data": {"ip": IP}}]},
        "extra": {"customer": EMAIL}, "contexts": {"runtime": {"name": "CPython"}, "customer": {"email": EMAIL}},
    }
    cleaned = monitoring.scrub(copy.deepcopy(event))
    text = json.dumps(cleaned)
    for personal in (EMAIL, IP, COOKIE, PASSWORD, "Namans-MacBook", "2001:db8"):
        assert personal not in text, personal
    assert cleaned["request"] == {"method": "POST", "url": "http://[ip]:8002/api/auth/login",
                                  "headers": {"User-Agent": "Firefox"}}
    assert "[email]" in cleaned["exception"]["values"][0]["value"] and "[ip]" in cleaned["exception"]["values"][0]["value"]
    assert cleaned["contexts"] == {"runtime": {"name": "CPython"}}


def test_monitoring_a_real_crash_is_reported_without_personal_data(sentry_on):
    """A small FastAPI app crashes during a request full of personal data; the SDK + scrub() report it."""
    crashing = FastAPI()

    @crashing.post("/boom")
    async def boom(request: Request):
        secret_variable = SECRET_VAR   # a local variable: must not be sent
        await request.body()
        raise RuntimeError(f"import failed for {EMAIL} at {IP} ({len(secret_variable)})")

    client = Client(crashing)
    client.cookies["crq_session"] = COOKIE
    with pytest.raises(RuntimeError):
        client.request("POST", f"/boom?email={EMAIL}", json={"password": PASSWORD, "email": EMAIL},
                       headers={"x-forwarded-for": IP, "user-agent": "TestBrowser"})
    sentry_sdk.flush(timeout=2)
    events = sent_events()
    assert len(events) == 1
    event = events[0]
    assert event["exception"]["values"][-1]["type"] == "RuntimeError"
    assert "import failed for [email] at [ip]" in event["exception"]["values"][-1]["value"]
    raw = sent_bytes()
    for personal in (EMAIL, IP, COOKIE, PASSWORD, SECRET_VAR):
        assert personal.encode() not in raw, personal
    assert event.get("request", {}).keys() <= {"method", "url", "headers"}
    assert event.get("server_name") in (None, "crq")
    assert "user" not in event


def test_monitoring_messages_and_error_logs_are_scrubbed_too(sentry_on):
    sentry_sdk.add_breadcrumb(message=f"looked up {EMAIL}", data={"ip": IP})
    logging.getLogger("evergreen-risk").error("alert could not be sent to %s from %s", EMAIL, IP)
    sentry_sdk.capture_message(f"alert could not be sent to {EMAIL} from {IP}")
    sentry_sdk.flush(timeout=2)
    raw = sent_bytes()
    assert sent_events() and EMAIL.encode() not in raw and IP.encode() not in raw
    assert b"alert could not be sent to [email] from [ip]" in raw


def test_monitoring_test_command_sends_one_harmless_error(sentry_on, monkeypatch):
    assert monitoring.main(["--test"], transport=FakeTransport) == 0
    events = sent_events()
    assert len(events) == 1 and "CRQ Sentry test" in events[0]["exception"]["values"][0]["value"]


def test_monitoring_is_wired_in_and_keys_stay_out_of_git():
    assert "monitoring.init_error_reporting()" in (ROOT / "app" / "main.py").read_text()
    assert "SENTRY_DSN=\n" in (ROOT / ".env.example").read_text()
    assert "sentry-sdk" in (ROOT / "requirements.txt").read_text()
    assert "sentry-sdk==" in (ROOT / "requirements-lock.txt").read_text()



CRASH_IN_CRQ = """
import json, sys
import sentry_sdk
from sentry_sdk.transport import Transport
sent = []
class FakeTransport(Transport):
    def capture_envelope(self, envelope):
        sent.append(envelope)
import app.monitoring as monitoring
real_options = monitoring.options
monitoring.options = lambda dsn, transport=None: real_options(dsn, FakeTransport)   # no network, ever
from app.db.seed import seed_assets
seed_assets(demo=True)
from app.main import app                     # Sentry is switched on here, before the app is built
import app.api.routes as routes
from tests.asgi_client import Client
EMAIL, IP, SECRET = sys.argv[1:4]
client = Client(app)
assert client.post("/api/auth/signup", json={"email": EMAIL, "password": "a-long-password-1"}).status == 201
def broken(org_id):
    customer_note = EMAIL + SECRET           # a local variable: must not be sent
    raise RuntimeError("dashboard failed for " + EMAIL + " " + str(len(customer_note)))
routes.dashboard_payload = broken
try:
    client.get("/api/dashboard", headers={"x-forwarded-for": IP})
except RuntimeError:
    pass
sentry_sdk.flush(timeout=2)
raw = b"".join(e.serialize() for e in sent)
events = [item.get_event() for e in sent for item in e.items if item.get_event()]
print(json.dumps({"events": len(events), "value": events[0]["exception"]["values"][-1]["value"] if events else None,
                  "leaks": [p for p in (EMAIL, IP, SECRET, client.cookies.get("crq_session", "?")) if p.encode() in raw]}))
"""


def test_monitoring_a_crash_inside_crq_is_reported_without_personal_data(tmp_path):
    """As in real use: SENTRY_DSN is set before CRQ starts (fresh process, temporary database, fake transport)."""
    env = {**os.environ, "SENTRY_DSN": FAKE_DSN, "DATABASE_URL": f"sqlite:///{tmp_path / 'crash.db'}", "DATA_MODE": "real",
           "CRQ_ENV_FILE": str(tmp_path / "test.env"), "CRQ_SCHEDULER": "off", "PYTHONDONTWRITEBYTECODE": "1",
           "SENTRY_AGENT_HINTS": "0"}
    for name in ("CRQ_PUBLIC_DEMO", "CRQ_SECRET_KEY"):
        env.pop(name, None)
    done = subprocess.run([sys.executable, "-c", CRASH_IN_CRQ, EMAIL, IP, SECRET_VAR], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["events"] == 1 and result["value"].startswith("dashboard failed for [email]")
    assert result["leaks"] == []
