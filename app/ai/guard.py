"""Number guard: AI text may only contain numbers that exist in the input facts.

S8-T3 (this first version) is strict and simple: every number written in the AI text must appear,
written the same way, in the facts (their names or values). Anything else rejects the whole text and
CRQ shows the template instead. S8-T4 widens this to every way a number can be written
(12,40,000 · 12.4 lakh · ₹12.4L · 45% · Hindi / Gujarati digits) without letting invented numbers in.
"""
import re

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def numbers_in(text):
    return [match.group().rstrip(".,") for match in NUMBER.finditer(text or "")]


def allowed_numbers(facts):
    allowed = set()
    for fact in facts:
        allowed.update(numbers_in(f"{fact['name']} {fact['text']}"))
    return allowed


def check(text, facts):
    """(ok, problems): ok is False when the text holds a number that is not in the facts."""
    allowed = allowed_numbers(facts)
    invented = [number for number in numbers_in(text) if number not in allowed]
    return not invented, [f"number not in the input data: {number}" for number in invented]
