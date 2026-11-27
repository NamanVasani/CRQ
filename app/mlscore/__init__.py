"""The CRQ exploit-prediction model as a second opinion next to EPSS (S6-T7).

CRQ never runs the model itself: `python -m ml.train` writes a score list
(ml/models/crq_model_scores.csv.gz: CVE -> chance of KEV within 365 days). This module only reads it,
so the running app needs no ML packages and no network.

Switch (environment variable CRQ_ML_MODEL, read when CRQ starts):
- "off":    nothing is shown and nothing changes.
- "show" (default): each CVE shows "CRQ model: X%" next to EPSS. λ and every ₹ number are unchanged.
- "lambda": also an optional, documented λ input: each CVE's chance in λ uses the HIGHER of EPSS and
            the CRQ model (cautious; heuristic, like EPSS's own use in λ). Labelled wherever λ is shown.

With "off" or "show", every risk result is exactly what it was before Stage 6 (tested).
If the score file is missing, CRQ behaves as "off" and says "CRQ model: not built".
"""
import csv
import gzip
import os
from pathlib import Path

from app.config import ROOT

MODES = ("off", "show", "lambda")
DEFAULT_SCORES = ROOT / "ml" / "models" / "crq_model_scores.csv.gz"
SOURCE = ("CRQ model (Stage 6, model card ml/models/model_card.md): chance this CVE reaches CISA KEV within "
          "365 days of publication. A second opinion next to EPSS; roughly ties with EPSS on the 2024-25 test "
          "and its top scores run 2-3x high. A low score never means safe.")
LAMBDA_NOTE = ("Optional input switched on (CRQ_ML_MODEL=lambda): each CVE's chance in λ uses the higher of "
               "EPSS and the CRQ model. Heuristic, like EPSS's own use in λ.")

_cache = {}


def mode():
    value = os.getenv("CRQ_ML_MODEL", "show").strip().lower()
    return value if value in MODES else "off"


def scores_path():
    return Path(os.getenv("CRQ_ML_SCORES", str(DEFAULT_SCORES)))


def load(path=None):
    """{"version", "trained_on", "kev_as_of", "scores": {cve: (probability, in_range)}} or None when missing."""
    path = Path(path or scores_path())
    if not path.is_file():
        return None
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _cache:
        _cache.clear()
        with gzip.open(path, "rt", newline="") as handle:
            head = dict(part.split(":", 1) for part in handle.readline().lstrip("#").strip().split(",") if ":" in part)
            reader = csv.reader(handle)
            next(reader)
            scores = {cve: (float(p), r == "1") for cve, p, r in reader}
        _cache[key] = {"version": head.get("version"), "trained_on": head.get("trained_on"),
                       "kev_as_of": head.get("kev_as_of"), "scores": scores}
    return _cache[key]


def score(cve_id):
    """What the UI shows for one CVE, or None when the model is off.

    {"probability": float | None, "version", "text", "source"}; probability None = not scored.
    """
    if mode() == "off":
        return None
    data = load()
    if data is None:
        return {"probability": None, "version": None, "text": "CRQ model: not built (run python -m ml.train)", "source": SOURCE}
    found = data["scores"].get(cve_id)
    if found is None:
        return {"probability": None, "version": data["version"], "text": "CRQ model: not scored (CVE not in its data)", "source": SOURCE}
    probability, in_range = found
    text = f"CRQ model: {probability:.1%}" + ("" if in_range else " (older CVE than its training data: less reliable)")
    return {"probability": probability, "version": data["version"], "text": text, "source": SOURCE}


class ModelIntel:
    """A CVE's threat data with EPSS replaced by max(EPSS, CRQ model) for λ only (mode "lambda")."""

    def __init__(self, row, probability):
        self._row = row
        self.raw_epss = row.epss
        self.crq_model = probability
        self.epss = max(row.epss or 0.0, probability)

    def __getattr__(self, name):
        return getattr(self._row, name)


def for_lambda(intel):
    """The intel dict λ should use: the very same dict unless mode is "lambda" and scores exist."""
    data = load() if mode() == "lambda" else None
    if data is None:
        return intel
    out = {}
    for cve, row in intel.items():
        found = data["scores"].get(cve)
        out[cve] = ModelIntel(row, found[0]) if found else row
    return out


def lambda_used():
    return mode() == "lambda" and load() is not None
