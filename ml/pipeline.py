"""Shared steps of the Stage 6 pipeline: load + label + split, and the baseline scores.

Every step reads only local files (ml/data/processed and ml/data/raw); no network.
"""
from pathlib import Path

import pandas as pd

from ml import baselines, features, labels, metrics, split

HERE = Path(__file__).resolve().parent
PROCESSED = HERE / "data" / "processed"
RAW = HERE / "data" / "raw"


def load(processed=PROCESSED, raw=RAW, n_days=labels.N_DAYS, test_start=split.TEST_START, as_of=None):
    """{"cves", "labelled", "train", "test", "dates", "as_of", "raw", "summary"}.

    as_of defaults to the newest KEV date in the data (the KEV catalogue date).
    """
    cves = pd.read_parquet(Path(processed) / "cves.parquet")
    as_of = pd.Timestamp(as_of) if as_of is not None else cves["kev_date_added"].max()
    labelled = labels.add_label(cves, baselines.snapshot_dates(Path(raw)), as_of, n_days)
    train, test, dates = split.make_split(labelled, as_of, n_days, test_start)
    return {"cves": cves, "labelled": labelled, "train": train, "test": test, "dates": dates,
            "as_of": as_of, "raw": Path(raw), "summary": labels.label_summary(labelled)}


def test_epss(data):
    """EPSS at each test CVE's prediction date (cached on data)."""
    if "test_epss" not in data:
        data["test_epss"] = baselines.epss_at_prediction(data["test"], data["raw"])
    return data["test_epss"]


def baseline_results(data):
    """{model name: metrics} for the three baselines on the test period."""
    train, test, history = data["train"], data["test"], data["cves"]
    builder = features.FeatureBuilder().fit(train)
    lr = baselines.logistic_regression(builder.tabular(train, history), train["label"].to_numpy())
    lr_score = lr.predict_proba(builder.tabular(test, history).to_numpy())[:, 1]
    epss = test_epss(data)
    data["baseline_scores"] = {"CVSS only": baselines.cvss_only(test), "Logistic regression": lr_score,
                               "EPSS (on prediction date)": epss.fillna(0).to_numpy()}
    data["epss_missing"] = int(epss.isna().sum())
    y = test["label"].to_numpy()
    return {"CVSS only": metrics.evaluate(y, data["baseline_scores"]["CVSS only"], calibrated=False),
            "Logistic regression": metrics.evaluate(y, lr_score, calibrated=False),
            "EPSS (on prediction date)": metrics.evaluate(y, data["baseline_scores"]["EPSS (on prediction date)"])}
