"""S8-T6: rule-based vs NLP name matcher on the hand-labelled set (tests/fixtures/names_labelled_full.csv).

Rows are split by a fixed fingerprint of the typed name: "tune" (thresholds are chosen here) and
"test" (held out: only used to report). Scores per matcher:
    correct = the right product, or no match when the label says none;
    wrong   = a DIFFERENT product (the dangerous mistake);
    missed  = no match although there was a right answer ("ask" = a suggestion shown to the user).
Run: .venv/bin/python docs/compare_name_matchers.py
"""
import csv
import hashlib
import itertools
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.intel import names, nlp_names  # noqa: E402

LABELLED = ROOT / "tests" / "fixtures" / "names_labelled_full.csv"


def rows():
    with LABELLED.open(newline="") as handle:
        return list(csv.DictReader(handle))


def part(row):
    return "tune" if hashlib.sha256(f"{row['vendor']}|{row['product']}".encode()).digest()[0] % 2 == 0 else "test"


def score(data, matcher):
    result = {"rows": len(data), "correct": 0, "wrong": 0, "missed": 0, "asked": 0, "asked_right": 0}
    for row in data:
        got, asked = matcher(row["vendor"], row["product"])
        got = got.entry_id if got else ""
        if got == row["expected"]:
            result["correct"] += 1
        elif got:
            result["wrong"] += 1
        else:
            result["missed"] += 1
        if asked:
            result["asked"] += 1
            result["asked_right"] += asked.entry_id == row["expected"]
    result["accuracy"] = round(result["correct"] / max(1, result["rows"]), 3)
    return result


def rule(vendor, product):
    return names.match(vendor, product), None


def tune(data):
    """The strictest-to-loosest grid; best accuracy with NO wrong match on the tuning rows."""
    best = None
    for high, margin, low in itertools.product([0.6, 0.65, 0.7, 0.72, 0.75, 0.8, 0.85, 0.9], [0.05, 0.1, 0.15, 0.2], [0.4, 0.45, 0.5]):
        if low >= high:
            continue
        found = score(data, lambda v, p: nlp_names.match_with_nlp(v, p, high=high, margin=margin, low=low))
        key = (found["wrong"] == 0, found["correct"], high)   # no wrong match first, then accuracy, then stricter
        if best is None or key > best[0]:
            best = (key, {"high": high, "margin": margin, "low": low}, found)
    return best[1], best[2]


def main():
    data = rows()
    tune_rows, test_rows = [r for r in data if part(r) == "tune"], [r for r in data if part(r) == "test"]
    chosen, tuned = tune(tune_rows)
    print(f"rows: {len(data)} (tune {len(tune_rows)}, held-out test {len(test_rows)}); chosen thresholds: {chosen}")
    for name, subset in (("tune", tune_rows), ("held-out test", test_rows), ("all", data)):
        for label, matcher in (("rule-based", rule),
                               ("rule + NLP", lambda v, p: nlp_names.match_with_nlp(v, p, **chosen))):
            print(f"{name:14} {label:11} {score(subset, matcher)}")
    print("\nNLP decisions on the held-out rows the rules missed:")
    for row in test_rows:
        if not names.match(row["vendor"], row["product"]):
            verdict, entry, confidence = nlp_names.decide(row["vendor"], row["product"], **chosen)
            mark = "ok " if (entry or "") == row["expected"] or (verdict != "match" and not row["expected"]) else "BAD" if verdict == "match" else "   "
            print(f" {mark} {row['vendor']!r:>12} {row['product']!r:32} → {verdict:5} {entry or '':40} {confidence:.2f} (label: {row['expected'] or 'none'})")


if __name__ == "__main__":
    main()
