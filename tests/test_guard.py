"""S8-T4: the number guard. Every number in AI text must exist in the input facts, however it is written
(12,40,000 · 12.4 lakh · ₹12.4L · 45% · Hindi / Gujarati digits). An invented number rejects the text."""
import pytest
from hypothesis import given, strategies as st

import app.ai.explainer as explainer
import app.ai.ollama as ollama
from app.ai.guard import check, mentions

FACTS = [
    {"key": "cve", "name": "Weakness", "text": "CVE-2021-44228", "value": None},
    {"key": "software", "name": "Software", "text": "Apache Log4j 2.14.1", "value": None},
    {"key": "kev", "name": "On CISA KEV", "text": "yes, on the list since 2021-12-10", "value": None},
    {"key": "epss", "name": "Chance of being exploited in the next 30 days (EPSS)", "text": "45.2%", "value": 0.4523, "kind": "probability"},
    {"key": "cvss", "name": "Severity, out of 10 (CVSS)", "text": "7.5", "value": 7.5, "kind": "plain"},
    {"key": "ale", "name": "Expected loss per year", "text": "₹12,43,567 (about ₹12.4 lakh)", "value": 1243567, "kind": "money"},
    {"key": "p95", "name": "Bad-year loss (P95: 1 year in 20 is worse)", "text": "₹1,33,32,398 (about ₹1.3 crore)", "value": 13332398, "kind": "money"},
]


@pytest.mark.parametrize("text", [
    "It could cost ₹12,43,567 a year.",
    "It could cost ₹1,243,567 a year.",            # international grouping
    "It could cost about ₹12.4 lakh a year.",
    "It could cost about ₹12.4L a year.",
    "It could cost about Rs. 12.4 lakh a year.",
    "It could cost about ₹12 lakh a year.",          # rounded further: still the fact
    "It could cost about ₹1.24 million a year.",
    "A bad year could cost ₹1.3 crore.",
    "A bad year could cost ₹133 lakh.",
    "There is a 45% chance of attack, and 45.2% to be exact.",
    "There is a 45 percent chance of attack.",
    "Severity 7.5 out of 10; Log4j 2.14.1; CVE-2021-44228 listed since 2021-12-10; 1 year in 20 is worse.",
    "इससे साल में लगभग ₹१२.४ लाख का नुकसान हो सकता है और हमले की संभावना ४५ प्रतिशत है।",   # Hindi digits
    "इससे बुरे साल में ₹१,३३,३२,३९८ का नुकसान हो सकता है।",
    "આનાથી વર્ષે આશરે ₹૧૨.૪ લાખનું નુકસાન થઈ શકે છે અને હુમલાની શક્યતા ૪૫% છે.",          # Gujarati digits
    "આનાથી ખરાબ વર્ષમાં ₹૧.૩ કરોડનું નુકસાન થઈ શકે છે.",
    "Patch it now.",                                                                       # no numbers at all
])
def test_guard_accepts_every_way_of_writing_a_real_number(text):
    ok, problems = check(text, FACTS)
    assert ok, problems


@pytest.mark.parametrize("text, bad", [
    ("It could cost ₹13 lakh a year.", "₹13 lakh"),
    ("It could cost ₹12.5 lakh a year.", "₹12.5 lakh"),
    ("It could cost ₹12.4 crore a year.", "₹12.4 crore"),
    ("It could cost ₹45 lakh a year.", "₹45 lakh"),
    ("It could cost ₹12,40,001 a year.", "₹12,40,001"),
    ("There is a 46% chance of attack.", "46%"),
    ("There is a 7.5% chance of attack.", "7.5%"),       # a real number, but not a percentage fact
    ("It could cost ₹45.", "₹45"),                       # the EPSS number used as money
    ("It is 3 times more likely to be attacked.", "3"),
    ("इससे ₹१३ लाख का नुकसान हो सकता है।", "₹13 लाख"),
    ("આનાથી ₹૧૫ લાખનું નુકસાન થઈ શકે છે.", "₹15 લાખ"),
    ("It could cost twelve lakh rupees.", "lakh"),
    ("Attacks are twice as likely.", "twice"),
    ("इससे बारह लाख का नुकसान हो सकता है।", "लाख"),
])
def test_guard_rejects_an_invented_number(text, bad):
    ok, problems = check(text, FACTS)
    assert not ok and any(bad in problem for problem in problems), problems


def test_guard_reads_amounts_and_their_precision():
    [m] = mentions("₹12.4 lakh")
    assert (m["value"], m["step"], m["kind"]) == (1240000.0, 10000.0, "money")
    [m] = mentions("४५%")
    assert (m["value"], m["kind"]) == (45.0, "percent")
    [m] = mentions("10 m away")                     # a bare "m" is not money
    assert m["kind"] == "plain"


@given(st.integers(min_value=1, max_value=10**9))
def test_guard_any_invented_rupee_amount_is_rejected(amount):
    """Whatever whole-rupee amount the AI invents, it is rejected unless it IS a fact's amount."""
    from app.risk.convergence import indian_digits
    ok, _ = check(f"It could cost ₹{indian_digits(amount)} a year.", FACTS)
    assert ok == (amount in (1243567, 13332398))


@given(st.integers(min_value=0, max_value=100))
def test_guard_any_invented_percentage_is_rejected(value):
    ok, _ = check(f"The chance is {value}%.", FACTS)
    assert ok == (value == 45)


def test_guard_in_the_explainer_rejects_invented_hindi_number(stored_db, monkeypatch):
    """End to end: AI text with an invented amount (in Hindi digits) never reaches the user."""
    monkeypatch.setattr(ollama, "_post", lambda *a: {"response": "इससे हर साल ₹९९ लाख का नुकसान हो सकता है।"})
    said = explainer.explain(1, "EIS-WEB-01", "CVE-2021-44228")
    assert said["source"] == "template" and "₹99 लाख" in said["note"] and "९९" not in said["text"]


def test_guard_in_the_explainer_accepts_a_rounded_real_amount(stored_db, monkeypatch):
    facts = explainer.build_facts(1, "EIS-WEB-01", "CVE-2021-44228")["facts"]
    ale = next(f for f in facts if f["key"] == "ale")
    lakh = f"{ale['value'] / 1e5:.1f}"
    monkeypatch.setattr(ollama, "_post", lambda *a: {"response": f"This could cost about ₹{lakh} lakh a year. Fix it soon."})
    said = explainer.explain(1, "EIS-WEB-01", "CVE-2021-44228")
    assert said["source"] == "ai", said["note"]
