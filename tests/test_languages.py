"""S8-T5: explanations in English, Hindi and Gujarati, chosen per user. Templates in every language use
the real facts (and pass the number guard); the local AI is asked to write in the chosen language and
its answer is checked the same way. The model is always replaced in these tests."""
import pytest

import app.ai.explainer as explainer
import app.ai.ollama as ollama
from app.ai import guard
from app.main import app
from tests.asgi_client import Client

WEB, LOG4SHELL = "EIS-WEB-01", "CVE-2021-44228"
HINDI_DIGITS = str.maketrans("0123456789", "०१२३४५६७८९")


def built():
    return explainer.build_facts(1, WEB, LOG4SHELL)


@pytest.mark.parametrize("language, words", [("en", "runs"), ("hi", "चलता है"), ("gu", "ચાલે છે")])
@pytest.mark.parametrize("label", ["affected", "possibly_affected", "unknown", "not_affected", "hand-typed"])
def test_languages_templates_use_the_real_numbers_and_pass_the_guard(stored_db, language, words, label):
    facts = built()["facts"]
    text = explainer.template_text(facts, label, language)
    assert words in text
    for key in ("epss", "cvss"):
        assert next(f["text"] for f in facts if f["key"] == key) in text
    ale = next(f for f in facts if f["key"] == "ale")
    assert ale["text"].split(" (")[0] in text                  # the whole-rupee figure, unchanged
    ok, problems = guard.check(text, facts)                    # our own sentences obey the same rule
    assert ok, problems


def test_languages_unknown_is_never_called_safe_in_any_language(stored_db):
    facts = built()["facts"]
    assert "can't rule it out" in explainer.template_text(facts, "unknown", "en")
    assert "सुरक्षित नहीं मान सकता" in explainer.template_text(facts, "unknown", "hi")
    assert "સુરક્ષિત માની શકતું નથી" in explainer.template_text(facts, "unknown", "gu")


def test_languages_lakh_and_not_known_are_translated(stored_db):
    assert explainer.localise("₹12,43,567 (about ₹12.4 lakh)", explainer.WORDS["hi"]) == "₹12,43,567 (लगभग ₹12.4 लाख)"
    assert explainer.localise("₹1,33,32,398 (about ₹1.3 crore)", explainer.WORDS["gu"]) == "₹1,33,32,398 (આશરે ₹1.3 કરોડ)"
    assert explainer.localise("not known", explainer.WORDS["gu"]) == "ખબર નથી"


def test_languages_ai_is_asked_in_the_chosen_language_and_checked(stored_db, monkeypatch):
    facts = built()["facts"]
    epss = next(f["text"] for f in facts if f["key"] == "epss").translate(HINDI_DIGITS)   # "२०.०%"
    calls = []

    def fake(path, payload, wait):
        calls.append(payload)
        return {"response": f"आपके पोर्टल में Log4j की गंभीर कमज़ोरी है। अगले 30 दिनों में हमले की संभावना {epss} है। इसे जल्दी ठीक करें।"}
    monkeypatch.setattr(ollama, "_post", fake)
    said = explainer.explain(1, WEB, LOG4SHELL, "hi")
    assert said["source"] == "ai" and said["language"] == "hi" and "२०.०%" in said["text"]   # Hindi digits accepted
    assert "Hindi" in calls[0]["system"] and calls[0]["prompt"].endswith("in Hindi.")
    english = explainer.explain(1, WEB, LOG4SHELL, "en")
    assert len(calls) == 2 and calls[1]["prompt"].endswith("in English.")   # each language is asked and cached separately
    assert english["language"] == "en"


def test_languages_invented_gujarati_amount_is_rejected(stored_db, monkeypatch):
    monkeypatch.setattr(ollama, "_post", lambda *a: {"response": "આનાથી વર્ષે ₹૯૯ લાખનું નુકસાન થઈ શકે છે."})
    said = explainer.explain(1, WEB, LOG4SHELL, "gu")
    assert said["source"] == "template" and said["text"].startswith("Logistics Customer Portal પર")
    assert "૯૯" not in said["text"]


def test_languages_each_user_chooses_and_it_is_remembered(stored_db, monkeypatch):
    monkeypatch.setenv("CRQ_AI", "off")
    owner = Client(app)
    assert owner.signup("boss@example.in", "correct horse battery").status == 201
    assert owner.get("/api/ai/status").json()["language"] == "en"
    assert owner.put("/api/ai/language", json={"language": "gu"}).status == 200
    said = owner.post("/api/ai/explain", json={"asset_id": WEB, "cve_id": LOG4SHELL}).json()
    assert said["language"] == "gu" and "ચાલે છે" in said["text"]
    assert owner.get("/api/ai/status").json()["language"] == "gu"
    assert owner.put("/api/ai/language", json={"language": "fr"}).status == 422
    assert owner.get("/api/audit").json()["entries"][0]["action"] == "account.language"
    report = owner.get("/report").body.decode()
    assert "ચાલે છે" in report                                    # the report's plain words follow the reader
    code = owner.post("/api/orgs/current/invites", json={"role": "viewer"}).json()["code"]
    viewer = Client(app)
    assert viewer.post("/api/auth/signup", json={"email": "v@example.in", "password": "viewer password", "invite": code}).status == 201
    assert viewer.put("/api/ai/language", json={"language": "hi"}).status == 200   # a viewer sets their own
    assert "चलता है" in viewer.post("/api/ai/explain", json={"asset_id": WEB, "cve_id": LOG4SHELL}).json()["text"]
    assert owner.get("/api/ai/status").json()["language"] == "gu"   # the owner's choice is untouched


def test_languages_unknown_language_is_refused(stored_db):
    with pytest.raises(explainer.NotFound):
        explainer.explain(1, WEB, LOG4SHELL, "fr")


@pytest.mark.parametrize("text", ["It could cost you up to {ale} a year.", "इससे {ale} तक का नुकसान हो सकता है।",
                                  "આનાથી {ale} સુધીનું નુકસાન થઈ શકે છે."])
def test_languages_an_average_is_never_called_a_maximum(stored_db, monkeypatch, text):
    """Real numbers but a wrong meaning: the expected loss is an average, not "up to". Rejected in every language."""
    ale = next(f["text"] for f in built()["facts"] if f["key"] == "ale").split(" (")[0]
    monkeypatch.setattr(ollama, "_post", lambda *a: {"response": text.format(ale=ale)})
    said = explainer.explain(1, WEB, LOG4SHELL)
    assert said["source"] == "template" and "maximum" in said["note"]
