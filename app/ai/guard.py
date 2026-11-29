"""Number guard (S8-T4): AI text may only contain numbers that exist in the input facts.

Code pulls every number out of the AI's text and checks each one against the facts the AI was given.
One number that isn't there, and the whole text is rejected: CRQ shows the template instead.
"Asking the AI nicely" is not enough: a language model writes likely-sounding words, so it can write a
confident, wrong figure. Only a check in code is reliable.

Ways of writing a number it understands (otherwise correct Hindi or Gujarati text would be rejected):
- digit groups: 12,40,000 (Indian) and 1,240,000 (international); decimals: 12.4;
- Hindi (Devanagari) digits १२३ and Gujarati digits ૧૨૩ (turned into 0–9 first);
- money: ₹ / Rs / Rs. / INR before the number;
- size words after it: lakh / lac / L, crore / cr, thousand / K, million / mn / M (only after ₹),
  लाख, करोड़ / करोड, हज़ार / हजार (Hindi), લાખ, કરોડ, હજાર (Gujarati);
- percent: %, percent, per cent, प्रतिशत, ટકા.

A number in the text is accepted when
1. it is written exactly as in a fact (CVE numbers, versions, dates, "1 in 20", "out of 10"), or
2. its value equals a fact's value ROUNDED to the precision the text shows, and the kind matches.
   "₹12.4 lakh" shows steps of ₹10,000, so it fits a fact of ₹12,43,567 (→ ₹12,40,000) but not
   ₹12,56,000. "45%" fits an EPSS of 0.4523. ₹ / lakh only match money facts; % only percentages.
Numbers written as words ("twelve lakh", "double", "बारह लाख") are rejected: they can't be checked.
"""
import re

DIGITS = str.maketrans("०१२३४५६७८९૦૧૨૩૪૫૬૭૮૯", "01234567890123456789")
CVE_ID = re.compile(r"\bCVE-\d{4}-\d{4,}\b", re.IGNORECASE)
UNITS = {
    "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5, "लाख": 1e5, "લાખ": 1e5,
    "crore": 1e7, "crores": 1e7, "cr": 1e7, "करोड़": 1e7, "करोड": 1e7, "કરોડ": 1e7,
    "thousand": 1e3, "k": 1e3, "हज़ार": 1e3, "हजार": 1e3, "હજાર": 1e3,
    "million": 1e6, "mn": 1e6, "m": 1e6,
}
PERCENT_WORDS = ("%", "percent", "per cent", "प्रतिशत", "ટકા")
LETTERS = r"A-Za-z\u0900-\u097F\u0A80-\u0AFF"
LATIN_UNITS = sorted((u for u in UNITS if u.isascii()), key=len, reverse=True)
INDIC_UNITS = sorted((u for u in UNITS if not u.isascii()), key=len, reverse=True)
# Hindi and Gujarati endings may stick to the unit word (લાખનું "of lakh", लाखों "lakhs"), so only the
# English units need "no letter after" (else "3 large" would read as 3 lakh).
NUMBER = re.compile(
    r"(?P<money>₹|\bRs\.?|\bINR)?\s*"
    r"(?P<num>\d+(?:,\d+)*(?:\.\d+)*)"
    r"(?:\s*(?P<pct>" + "|".join(re.escape(w) for w in PERCENT_WORDS) + r")"
    r"|\s*(?P<unit>(?:" + "|".join(re.escape(u) for u in LATIN_UNITS) + r")(?![A-Za-z])|"
    + "|".join(re.escape(u) for u in INDIC_UNITS) + r"))?",
    re.IGNORECASE)
SIZE_WORDS = re.compile(r"(?<![A-Za-z])(lakhs?|lacs?|crores?|thousand|million|billion|hundred)(?![A-Za-z])|"
                        r"(लाख|करोड़|करोड|हज़ार|हजार|લાખ|કરોડ|હજાર)", re.IGNORECASE)
NUMBER_WORDS = re.compile(r"\b(twice|double|triple|half|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                          r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
                          r"sixty|seventy|eighty|ninety)\b", re.IGNORECASE)


def normalise(text):
    """Hindi / Gujarati digits → 0–9; CVE numbers removed (they are names, not amounts)."""
    return CVE_ID.sub(" ", (text or "").translate(DIGITS))


def literals(facts):
    """Every number written in the facts exactly as written (versions, dates, "1 in 20" …)."""
    found = set()
    for fact in facts:
        for match in re.finditer(r"\d+(?:[.,]\d+)*", normalise(f"{fact['name']} {fact['text']}")):
            found.add(match.group().rstrip(".,"))
    return found


def mentions(text):
    """Each number in the text: {"written", "number", "value", "step", "kind"} (money / percent / plain)."""
    found = []
    for match in NUMBER.finditer(normalise(text)):
        raw = match.group("num").rstrip(",")
        if raw.count(".") > 1:   # 2.14.1 is a version, not an amount: it must be written as in a fact
            found.append({"written": raw, "number": raw, "value": None, "step": None, "kind": "version"})
            continue
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        unit = (match.group("unit") or "").lower()
        if unit == "m" and not match.group("money"):
            unit = ""   # "10 m" (metres, minutes) is not money
        size = UNITS.get(unit, 1.0)
        kind = "percent" if match.group("pct") else ("money" if match.group("money") or unit else "plain")
        found.append({"written": match.group().strip(), "number": raw, "value": float(raw.replace(",", "")) * size,
                      "step": (10 ** -decimals) * size, "kind": kind})
    return found


def fact_values(facts):
    """(value, kind) pairs a number may match. Facts say their kind: money, probability or plain.
    A probability (0–1) may also be written as a percentage."""
    values = []
    for fact in facts:
        if fact.get("value") is None:
            continue
        kind, value = fact.get("kind", "plain"), float(fact["value"])
        values.append((value, "plain" if kind == "probability" else kind))
        if kind == "probability":
            values.append((value * 100, "percent"))
    return values


def rounds_to(value, written, step):
    """True when `value` rounded to the text's step equals the written amount."""
    return abs(round(value / step) * step - written) <= step * 1e-6 + 1e-9


ACCEPTS = {"money": ("money",), "percent": ("percent",), "plain": ("money", "plain", "percent")}


def spelled_numbers(text):
    """Amounts written in words: a size word with no digit just before it, or an English number word."""
    found = []
    for match in SIZE_WORDS.finditer(text):
        before = text[:match.start()].rstrip()
        if not before or not before[-1].isdigit():
            found.append(match.group())
    found += [match.group() for match in NUMBER_WORDS.finditer(text)]
    return found


def check(text, facts):
    """(ok, problems). ok is False as soon as one number is not in the facts."""
    clean = normalise(text)
    allowed, values = literals(facts), fact_values(facts)
    problems = [f"number written in words (can't be checked): {word}" for word in spelled_numbers(clean)]
    for mention in mentions(clean):
        if mention["kind"] in ("plain", "version") and mention["number"] in allowed:
            continue   # written exactly as in a fact (a version, a date, "out of 10")
        if mention["kind"] == "version":
            problems.append(f"number not in the input data: {mention['written']}")
            continue
        if not any(kind in ACCEPTS[mention["kind"]] and rounds_to(value, mention["value"], mention["step"])
                   for value, kind in values):
            problems.append(f"number not in the input data: {mention['written']}")
    return not problems, problems
