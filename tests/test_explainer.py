"""S8-T3: the local-AI explainer. A finding plus its numbers → 2–3 plain sentences, with the facts and
their sources. Cached. With the AI off or not running, the app uses template text and keeps working.

The model is ALWAYS replaced here (FakeModel); conftest makes the real Ollama unreachable.
Demo data (org 1): Logistics Customer Portal (EIS-WEB-01) lists CVE-2021-44228; fixed intel gives
EPSS 0.20 (20.0%) and CVSS 7.5 to every CVE, not in KEV.
"""
import json

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

import app.ai.explainer as explainer
import app.ai.ollama as ollama
import app.api.ai as ai_api
import app.api.audit as audit_api
from app.db.models import Explanation
from app.main import app
from app.services.assessment import dashboard_payload
from tests.asgi_client import Client
from tests.fake_request import OWNER, VIEWER, as_user

WEB, LOG4SHELL = "EIS-WEB-01", "CVE-2021-44228"


class FakeModel:
    """Stands in for Ollama: returns a fixed answer (built from the prompt's facts) and counts calls."""
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, path, payload, wait):
        self.calls.append((path, payload))
        answer = self.answer(payload["prompt"]) if callable(self.answer) else self.answer
        return {"response": answer, "done": True}


def fact_text(facts, key):
    return next(f["text"] for f in facts if f["key"] == key)


def good_answer(prompt):
    """A plain answer that copies numbers from the facts, as the system prompt asks."""
    line = {l.split(": ", 1)[0][2:]: l.split(": ", 1)[1] for l in prompt.splitlines() if l.startswith("- ")}
    epss = line["Chance of being exploited in the next 30 days (EPSS)"]
    ale = next(v for k, v in line.items() if k.startswith("Expected loss")).split(" (")[0]
    return (f"Your Logistics Customer Portal uses an old Log4j with a serious weakness. "
            f"There is a {epss} chance it is attacked within 30 days. It could cost you about {ale} a year, so fix it soon.")


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel(good_answer)
    monkeypatch.setattr(ollama, "_post", fake)
    return fake


def test_explainer_facts_are_real_numbers_with_sources(stored_db):
    facts = explainer.build_facts(1, WEB, LOG4SHELL)["facts"]
    asset = next(a for a in dashboard_payload(1)["assets"] if a["id"] == WEB)
    assert fact_text(facts, "epss") == "20.0%" and fact_text(facts, "cvss") == "7.5" and fact_text(facts, "kev") == "no"
    ale = next(f for f in facts if f["key"] == "ale")
    assert ale["value"] == round(asset["ale"]) and ale["text"].startswith("₹")   # the dashboard's own figure
    assert "10,000 simulated years" in ale["source"]
    assert all(f["source"] for f in facts)                                       # every fact says where it comes from
    assert fact_text(facts, "software") == "Apache Log4j 2.14.1"


def test_explainer_ai_off_uses_the_template_and_never_calls_the_model(stored_db, monkeypatch):
    monkeypatch.setenv("CRQ_AI", "off")
    monkeypatch.setattr(ollama, "_post", lambda *a: pytest.fail("the model must not be called"))
    said = explainer.explain(1, WEB, LOG4SHELL)
    assert said["source"] == "template" and "switched off" in said["note"]
    assert said["text"].startswith("Logistics Customer Portal runs Apache Log4j 2.14.1, which is listed by you as affected by CVE-2021-44228.")
    assert "20.0%" in said["text"] and "7.5 out of 10" in said["text"] and fact_text(said["facts"], "ale") in said["text"]


def test_explainer_ollama_not_running_falls_back_and_is_not_cached(stored_db):
    said = explainer.explain(1, WEB, LOG4SHELL)          # conftest: nothing answers on 127.0.0.1:11434
    assert said["source"] == "template" and "did not answer" in said["note"]
    with Session(stored_db) as db:
        assert db.scalar(select(func.count()).select_from(Explanation)) == 0   # the AI may try again later
    assert ollama.status()["reachable"] is False


def test_explainer_ai_text_is_used_cached_and_audited(stored_db, model):
    first = explainer.explain(1, WEB, LOG4SHELL, scope=audit_scope())
    assert first["source"] == "ai" and not first["cached"] and "20.0%" in first["text"]
    assert "Written by the local AI (gemma4:12b-it-qat)" in first["source_text"]
    second = explainer.explain(1, WEB, LOG4SHELL)
    assert second["cached"] and second["text"] == first["text"] and len(model.calls) == 1   # cached: fast
    path, payload = model.calls[0]
    assert path == "/api/generate" and payload["options"]["temperature"] == 0 and payload["options"]["seed"] == 42
    [entry] = audit_api.audit_log(OWNER)["entries"]
    assert entry["action"] == "explanation.generate" and entry["detail"]["accepted"] is True


def audit_scope():
    from app.auth.scope import Scope
    return Scope(user_id=1, email="owner@example.in", org_id=1, role="owner")


def test_explainer_prompt_holds_only_this_findings_facts(stored_db, model):
    explainer.explain(1, WEB, LOG4SHELL)
    prompt = model.calls[0][1]["prompt"] + model.calls[0][1]["system"]
    assert "Logistics Customer Portal" in prompt and "20.0%" in prompt
    for other in ("Partner File Exchange", "Corporate Email", "CVE-2023-34362"):   # other assets / CVEs stay out
        assert other not in prompt


def test_explainer_invented_number_is_rejected_and_template_used(stored_db, monkeypatch):
    fake = FakeModel("This could cost you ₹45 lakh a year and has a 97% chance of attack.")
    monkeypatch.setattr(ollama, "_post", fake)
    said = explainer.explain(1, WEB, LOG4SHELL)
    assert said["source"] == "template" and "rejected" in said["note"] and "45" in said["note"]
    assert "45 lakh" not in said["text"] and "97%" not in said["text"]
    again = explainer.explain(1, WEB, LOG4SHELL)
    assert again["cached"] and again["source"] == "template" and len(fake.calls) == 1   # not asked again for the same numbers


def test_explainer_new_numbers_give_a_new_explanation(stored_db, model):
    explainer.explain(1, WEB, LOG4SHELL)
    with Session(stored_db) as db:
        from app.db.models import CVEIntel
        db.get(CVEIntel, LOG4SHELL).epss = 0.95
        db.commit()
    said = explainer.explain(1, WEB, LOG4SHELL)
    assert not said["cached"] and "95.0%" in said["text"] and len(model.calls) == 2


def test_explainer_other_orgs_assets_are_not_found(stored_db, model):
    explainer.explain(1, WEB, LOG4SHELL)
    with pytest.raises(explainer.NotFound):
        explainer.explain(2, WEB, LOG4SHELL)
    answer = ai_api.ai_explain(as_user(org_id=2), {"asset_id": WEB, "cve_id": LOG4SHELL})
    assert answer.status_code == 404
    with pytest.raises(explainer.NotFound):
        explainer.explain(1, WEB, "CVE-2099-0001")   # not linked to this asset


def test_explainer_only_talks_to_an_ai_on_this_computer(stored_db, monkeypatch):
    tried = []
    monkeypatch.setattr(ollama, "urlopen", lambda *a, **k: tried.append(a) or pytest.fail("must not connect"))
    monkeypatch.setenv("CRQ_OLLAMA_URL", "http://ai.example.com:11434")
    said = explainer.explain(1, WEB, LOG4SHELL)
    assert said["source"] == "template" and "not local" in said["note"] and tried == []
    assert "not local" in ollama.status()["problem"]


def test_explainer_tidy_and_review_rules():
    assert explainer.tidy("**Fix it.**\n- Now ") == "Fix it. Now"
    facts = [{"key": "x", "name": "Score", "text": "7.5", "value": 7.5, "source": "t"}]
    assert explainer.review("The score is 7.5. Patch it.", facts)[0]
    assert explainer.review("The server is safe. Score 7.5.", facts)[1] == ["calls something safe"]
    assert "too long" in explainer.review("A. " * 6, facts)[1]


def test_explainer_api_viewer_can_ask_and_sees_the_facts(stored_db, model):
    owner = Client(app)
    assert owner.signup("boss@example.in", "correct horse battery").status == 201
    code = owner.post("/api/orgs/current/invites", json={"role": "viewer"}).json()["code"]
    viewer = Client(app)
    assert viewer.post("/api/auth/signup", json={"email": "v@example.in", "password": "viewer password", "invite": code}).status == 201
    answer = viewer.post("/api/ai/explain", json={"asset_id": WEB, "cve_id": "cve-2021-44228"})
    assert answer.status == 200 and answer.json()["source"] == "ai"
    assert {f["key"] for f in answer.json()["facts"]} >= {"epss", "cvss", "kev", "ale", "p95"}
    status = viewer.get("/api/ai/status").json()
    assert status["enabled"] and status["model"] == "gemma4:12b-it-qat"
    assert Client(app).post("/api/ai/explain", json={}).status in (401, 403)


def test_explainer_report_shows_plain_words_without_waiting_for_the_ai(stored_db, model, monkeypatch):
    from app.services.report import render_html, report_data
    before = report_data(1)
    assert len(before["plain_words"]) == 5 and model.calls == []                       # never waits for the AI
    assert all(p["by"].startswith("Template text") for p in before["plain_words"])
    explainer.explain(1, WEB, LOG4SHELL)                                                 # saved once from the UI
    after = report_data(1)
    web = next(p for p in after["plain_words"] if p["cve_id"] == LOG4SHELL)
    assert web["by"].startswith("Written by the local AI") and "In plain words" in render_html(after)
    monkeypatch.setenv("CRQ_AI", "off")
    assert all(p["by"].startswith("Template text") for p in report_data(1)["plain_words"])   # works with the AI off


def test_explainer_dashboard_and_findings_have_the_button():
    from app.config import WEB_DIR
    assert "plainWords" in (WEB_DIR / "static" / "js" / "dashboard.js").read_text()
    assert "plainWords" in (WEB_DIR / "static" / "js" / "findings.js").read_text()
    assert "/api/ai/explain" in (WEB_DIR / "static" / "js" / "ai.js").read_text()
