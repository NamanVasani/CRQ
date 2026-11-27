"""Features for the Stage 6 model, built without leakage (S6-T2).

Leakage = giving the model information from after the prediction time. Every column of
cves.parquet is listed in LEAKAGE_CHECKLIST as used or left out, with the reason.

The FeatureBuilder learns its word list (TF-IDF) and its CWE list from the TRAINING rows only
(fit), then turns any rows into numbers (transform). Popularity counts are point-in-time: for
each CVE they count only CVEs and KEV entries dated strictly BEFORE that CVE's publication date.
"""
import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer

USED, LEFT_OUT = "used", "left out"
# column -> (decision, reason). Risk "medium" = known at prediction time for most CVEs, but NVD may
# fill or change it later and the feed keeps no history; written in the model card's weaknesses.
LEAKAGE_CHECKLIST = {
    "cve_id": (LEFT_OUT, "an id, not a fact about the bug"),
    "published": (USED, "only to order time and for point-in-time counts; not a feature itself"),
    "year": (LEFT_OUT, "the test years are newer than every training year; the model can't learn them"),
    "last_modified": (LEFT_OUT, "LEAK: changes after publication, often because of exploitation news"),
    "vuln_status": (LEFT_OUT, "LEAK: today's NVD backlog status, not the status at prediction time"),
    "cvss_version": (USED, "set when NVD or the vendor scores the CVE, usually within days (medium risk: may be added or rescored later)"),
    "cvss_score": (USED, "same as cvss_version (medium risk)"),
    "cvss_severity": (LEFT_OUT, "just a banding of cvss_score, adds nothing"),
    "cvss_vector": (USED, "the attack vector, complexity, privileges, user interaction and impact parts (medium risk, as above)"),
    "cwe": (USED, "weakness type; set at analysis time (medium risk: may be added later)"),
    "cwe_all": (USED, "only the count of CWEs"),
    "nvd_vendor": (USED, "only through point-in-time popularity counts (medium risk: NVD adds CPEs during analysis)"),
    "nvd_product": (USED, "only through point-in-time popularity counts (medium risk, as above)"),
    "n_references": (USED, "number of links (medium risk: links are added over time and NVD keeps no dates; S6-T6 measures the model without it)"),
    "has_exploit_ref": (LEFT_OUT, "LEAK: an 'Exploit' link is often added months later, after attacks start"),
    "in_kev": (LEFT_OUT, "LEAK: this is the answer"),
    "kev_date_added": (LEFT_OUT, "LEAK: this is the answer (used only to build the label and past-KEV counts)"),
    "days_to_kev": (LEFT_OUT, "LEAK: this is the answer"),
    "kev_vendor": (LEFT_OUT, "LEAK: only filled for CVEs that are in KEV"),
    "kev_product": (LEFT_OUT, "LEAK: only filled for CVEs that are in KEV"),
    "kev_ransomware": (LEFT_OUT, "LEAK: only filled for CVEs that are in KEV"),
    "epss_latest": (LEFT_OUT, "LEAK: today's EPSS uses later attack data; EPSS is a baseline to beat, not an input"),
    "epss_percentile_latest": (LEFT_OUT, "LEAK: same as epss_latest"),
    "epss_latest_date": (LEFT_OUT, "LEAK: same as epss_latest"),
    "epss_first_date": (LEFT_OUT, "not about the bug"),
    "description": (USED, "the text written at publication (TF-IDF words); rarely rewritten later"),
}
FORBIDDEN = [column for column, (decision, _) in LEAKAGE_CHECKLIST.items() if decision == LEFT_OUT and column != "kev_date_added"]

# CVSS vector parts, mapped to CVSS 3 letters so v2, v3 and v4 vectors share columns.
PARTS = {"AV": "NALP", "AC": "LH", "PR": "NLH", "UI": "NR", "S": "UC", "C": "HLN", "I": "HLN", "A": "HLN"}
V2_MAP = {"Au": ("PR", {"N": "N", "S": "L", "M": "H"}), "C": ("C", {"C": "H", "P": "L", "N": "N"}),
          "I": ("I", {"C": "H", "P": "L", "N": "N"}), "A": ("A", {"C": "H", "P": "L", "N": "N"})}
V4_MAP = {"VC": "C", "VI": "I", "VA": "A"}
TOP_CWES = 40
SEED = 42


def parse_vector(vector):
    """'CVSS:3.1/AV:N/...' (or a v2 / v4 vector) -> {"AV": "N", ...} in CVSS 3 letters."""
    if not isinstance(vector, str) or not vector:
        return {}
    pairs = dict(part.split(":", 1) for part in vector.split("/") if ":" in part and not part.startswith("CVSS"))
    v2 = "Au" in pairs
    v4 = vector.startswith("CVSS:4")
    out = {}
    for key, value in pairs.items():
        if v2 and key in V2_MAP:
            name, mapping = V2_MAP[key]
            out[name] = mapping.get(value)
        elif v4 and key in V4_MAP:
            out[V4_MAP[key]] = value
        elif v4 and key == "UI":
            out["UI"] = "N" if value == "N" else "R"
        elif key in PARTS:
            out[key] = value
    return {k: v for k, v in out.items() if v and k in PARTS and v in PARTS[k]}


def _prior_counts(keys, times, event_keys, event_times):
    """For each (key, time): how many events with the same key happened strictly before time."""
    result = np.zeros(len(keys), dtype=float)
    events = pd.DataFrame({"k": event_keys, "t": event_times}).dropna()
    if events.empty:
        return result
    grouped = {k: np.sort(g["t"].to_numpy(dtype="datetime64[ns]")) for k, g in events.groupby("k")}
    t = pd.to_datetime(pd.Series(times)).to_numpy(dtype="datetime64[ns]")
    for i, key in enumerate(keys):
        found = grouped.get(key)
        if found is not None and isinstance(key, str):
            result[i] = np.searchsorted(found, t[i], side="left")
    return result


def popularity(frame, history):
    """Point-in-time vendor/product counts for the rows of frame, from all rows in history.

    history: the full CVE table (only its dates are compared, so the future can't leak in).
    """
    out = {}
    kev = history[history["kev_date_added"].notna()]
    for level in ("vendor", "product"):
        column = f"nvd_{level}"
        keys = frame[column].tolist()
        out[f"{level}_prior_cves"] = np.log1p(_prior_counts(keys, frame["published"], history[column], history["published"]))
        out[f"{level}_prior_kev"] = np.log1p(_prior_counts(keys, frame["published"], kev[column], kev["kev_date_added"]))
    out["vendor_missing"] = frame["nvd_vendor"].isna().astype(float).to_numpy()
    return out


class FeatureBuilder:
    """fit(train rows) learns the CWE list and the TF-IDF words; transform(rows, history) -> sparse matrix."""

    def __init__(self, max_words=2000, use_references=True):
        self.max_words = max_words
        self.use_references = use_references
        self.cwes = []
        self.text = None

    def fit(self, train):
        counts = train["cwe"].dropna().value_counts()
        self.cwes = sorted(counts.index[:TOP_CWES], key=lambda c: (-counts[c], c))
        self.text = TfidfVectorizer(max_features=self.max_words, min_df=3, stop_words="english",
                                    sublinear_tf=True, dtype=np.float32)
        self.text.fit(train["description"].fillna(""))
        return self

    def tabular(self, frame, history):
        """The non-text features as a DataFrame (also used by the logistic-regression baseline)."""
        cols = {}
        score = frame["cvss_score"].astype(float)
        cols["cvss_score"] = score.fillna(-1).to_numpy()
        cols["cvss_missing"] = score.isna().astype(float).to_numpy()
        for version in ("2.0", "3.0", "3.1", "4.0"):
            cols[f"cvss_v{version}"] = (frame["cvss_version"] == version).astype(float).to_numpy()
        vectors = [parse_vector(v) for v in frame["cvss_vector"]]
        for part, letters in PARTS.items():
            for letter in letters:
                cols[f"{part}_{letter}"] = np.array([float(v.get(part) == letter) for v in vectors])
        for cwe in self.cwes:
            cols[f"cwe_{cwe}"] = (frame["cwe"] == cwe).astype(float).to_numpy()
        cols["cwe_other"] = (frame["cwe"].notna() & ~frame["cwe"].isin(self.cwes)).astype(float).to_numpy()
        cols["cwe_missing"] = frame["cwe"].isna().astype(float).to_numpy()
        cols["n_cwe"] = frame["cwe_all"].fillna("").map(lambda s: len([c for c in s.split(";") if c])).astype(float).to_numpy()
        cols.update(popularity(frame, history))
        if self.use_references:
            cols["n_references"] = np.log1p(frame["n_references"].astype(float).fillna(0).to_numpy())
        cols["description_words"] = np.log1p(frame["description"].fillna("").str.split().str.len().astype(float).to_numpy())
        return pd.DataFrame(cols, index=frame.index)

    def transform(self, frame, history):
        """Sparse matrix [tabular | TF-IDF words] and the list of feature names."""
        table = self.tabular(frame, history)
        words = self.text.transform(frame["description"].fillna(""))
        names = list(table.columns) + [f"word:{w}" for w in self.text.get_feature_names_out()]
        return sparse.hstack([sparse.csr_matrix(table.to_numpy(dtype=np.float32)), words], format="csr"), names
