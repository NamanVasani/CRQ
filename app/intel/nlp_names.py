"""Smarter name matching (S8-T6, optional): character n-grams rank candidate products with a confidence.

The rule-based matcher (app.intel.names) only accepts exact names and aliases: "Postgress" or
"Zoho Book" give no match. This module compares the LETTERS of names instead: each name is cut into
overlapping 3-letter pieces (" po", "pos", "ost" …), rare pieces count more (TF-IDF), and two names are
as similar as the pieces they share (cosine similarity, 0 to 1). Plain Python, no new package.

DECISION (docs/evidence/S8/S8-T6-nlp-matcher.md, 230 hand-labelled names, thresholds chosen on one half
and checked on the other): as an AUTOMATIC matcher, rule + NLP was far more accurate (88% vs 65% on the
held-out half) but made 2 wrong matches where the rules made none ("Router" → MikroTik RouterOS,
"Accounting Software" → BUSY). A wrong match is worse than no match, so CRQ does NOT match automatically
with NLP. It is kept only as a suggestion, used by CRQ:
    suggest(vendor, product) → "did you mean Zoho Books? (confidence 0.68)" for a name the rules don't
    know. Nothing changes until the user edits the name; the rule-based matcher stays the only matcher.
match_with_nlp() (automatic) is kept for the recorded comparison and is not used by the app.
"""
import math
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from app.intel import names

# Chosen on the tuning half (docs/compare_name_matchers.py): no wrong match there, best accuracy.
HIGH = 0.65        # at or above: "match" (comparison only; the app never auto-matches with NLP)
MARGIN = 0.05      # the best must beat the second-best product by at least this much
LOW = 0.40         # at or above: worth suggesting to the user


@dataclass(frozen=True)
class Suggestion:
    entry_id: str
    product: str
    confidence: float


def grams(text, n=3):
    padded = f"  {text} "
    return Counter(padded[i:i + n] for i in range(len(padded) - n + 1))


@lru_cache(maxsize=1)
def index():
    """[(entry id, name grams)], idf per gram."""
    rows = []
    for entry in names.entries():
        if entry.get("picker"):
            continue   # FIX-M1: products added for the My Business dropdown are picked, not typed; the recorded experiment is unchanged
        vendor = names.clean_vendor(entry["vendor"])
        for name in {entry["product"], *entry["aliases"]}:
            cleaned = names.clean(name)
            for text in {cleaned, f"{vendor} {cleaned}".strip()}:
                if text:
                    rows.append((entry["id"], grams(text)))
    counts = Counter(gram for _, bag in rows for gram in bag)
    idf = {gram: math.log((1 + len(rows)) / (1 + count)) + 1 for gram, count in counts.items()}
    return [(entry_id, _weigh(bag, idf)) for entry_id, bag in rows], idf


def _weigh(bag, idf):
    vector = {gram: count * idf.get(gram, max(idf.values(), default=1.0)) for gram, count in bag.items()}
    norm = math.sqrt(sum(v * v for v in vector.values())) or 1.0
    return {gram: v / norm for gram, v in vector.items()}


def _cosine(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(gram, 0.0) for gram, v in a.items())


def rank(vendor, product, limit=3):
    """[(entry id, confidence)], best first, one row per product; only products the vendor fits."""
    rows, idf = index()
    typed = names.strip_version(names.clean(product))
    vendor_key = names.clean_vendor(vendor)
    if not typed:
        return []
    queries = [_weigh(grams(typed), idf)]
    if vendor_key:
        queries.append(_weigh(grams(f"{vendor_key} {typed}"), idf))
    best = {}
    for entry_id, vector in rows:
        score = max(_cosine(query, vector) for query in queries)
        if score > best.get(entry_id, 0.0):
            best[entry_id] = score
    fitting = [(i, s) for i, s in best.items() if names._vendor_fits(names._by_id(i), vendor_key)]
    return sorted(fitting, key=lambda pair: (-pair[1], pair[0]))[:limit]


def decide(vendor, product, high=HIGH, margin=MARGIN, low=LOW):
    """("match" | "ask" | "none", entry id or None, confidence)."""
    ranked = rank(vendor, product)
    if not ranked:
        return "none", None, 0.0
    (top, score), runner_up = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
    if score >= high and score - runner_up >= margin:
        return "match", top, round(score, 3)
    if score >= low:
        return "ask", top, round(score, 3)
    return "none", None, round(score, 3)


def match_with_nlp(vendor, product, **thresholds):
    """The rule-based answer when it has one; else a confident NLP match; else None (+ a suggestion)."""
    found = names.match(vendor, product)
    if found:
        return found, None
    verdict, entry_id, confidence = decide(vendor, product, **thresholds)
    if verdict == "none":
        return None, None
    entry = names._by_id(entry_id)
    if verdict == "ask":
        return None, Suggestion(entry_id, entry["product"], confidence)
    return names.NameMatch(entry_id, entry["vendor"], entry["product"], entry.get("cpe"), bool(entry.get("cloud")),
                           f"similar spelling (NLP), confidence {confidence:.2f}", names.cpes_of(entry)), None


def suggest(vendor, product):
    """A "did you mean …?" for a name the rule-based matcher doesn't know, or None. Never a match."""
    if names.match(vendor, product):
        return None
    ranked = rank(vendor, product)
    if not ranked or ranked[0][1] < LOW:
        return None
    if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < 0.01:
        return None   # two products fit equally ("Payment Gateway"): don't pick one for the user
    entry = names._by_id(ranked[0][0])
    shown = entry["product"] if entry["product"].lower().startswith(entry["vendor"].lower()) else f"{entry['vendor']} {entry['product']}"
    return Suggestion(entry["id"], shown, round(ranked[0][1], 2))
