"""RISK-T5: the calibrated loss figures and where each one comes from.

Every number that sizes a loss, a frequency, a risk level or a task cost is read from
app/calibration_sources.json. Each entry says its basis:
  sourced  = taken directly from a named public report,
  adjusted = derived from a named report by a written-down step (exchange rate, turnover scaling, …),
  estimate = a CRQ rule of thumb (no public figure fits Indian SMEs).
The file also lists the reports (name, year, page, URL, and whether they fit Indian SMEs) and a
review-by date (revisit every year). See docs/calibration.md.
"""
import json
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).parent / "calibration_sources.json"
BASES = ("sourced", "adjusted", "estimate")


@lru_cache(maxsize=1)
def data():
    return json.loads(PATH.read_text(encoding="utf-8"))


def value(key):
    """The calibrated value for a constant key (KeyError when the file does not list it)."""
    found = data()["constants"][key]["value"]
    return tuple(found) if isinstance(found, list) else found


def based_on(keys=None):
    """Short names of the reports behind these constants (all when None), e.g. "Cyentia IRIS 2025, Verizon DBIR 2025"."""
    book = data()
    ids = []
    for key, entry in book["constants"].items():
        if keys is None or key in keys:
            ids += [source for source in entry["sources"] if source not in ids]
    return ", ".join(book["sources"][source]["short"] for source in ids)


def public():
    """What the API shows: sources, every constant with its basis, the review-by date and a short 'Based on' line."""
    book = data()
    return {"version": book["version"], "checked_on": book["checked_on"], "review_by": book["review_by"],
            "based_on": based_on(), "basis_words": book["basis_words"], "usd_inr": book["usd_inr"],
            "sources": [{"id": key, **source} for key, source in book["sources"].items()],
            "constants": [{"key": key, **entry} for key, entry in book["constants"].items()]}
