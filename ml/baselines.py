"""Three simple baselines the Stage 6 model must be compared with (S6-T4).

1. CVSS only: rank CVEs by CVSS base score (what many teams do today).
2. Logistic regression on the same non-text features as the main model (a simple, honest model).
3. EPSS, the industry model, using each CVE's score FROM ITS PREDICTION DATE (the monthly snapshot
   on or after publication), never today's score: today's EPSS has seen later attack data.
   A CVE EPSS had not scored yet on that date gets 0 ("no opinion yet"), and that count is reported.

Run:  .venv/bin/python -m ml.baselines      prints the baseline table on the real test period
"""
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.build_dataset import read_epss_file
from ml.features import SEED


def cvss_only(rows):
    return (rows["cvss_score"].astype(float).fillna(0) / 10).to_numpy()


def logistic_regression(train_table, y_train):
    """A balanced logistic regression on the tabular features. Its probabilities are NOT calibrated
    (class_weight="balanced" pushes them up), so only its ranking metrics are meaningful."""
    model = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", C=0.1, max_iter=5000,
                                                               random_state=SEED))
    return model.fit(train_table.to_numpy(), y_train)


def snapshot_file(raw, day):
    return raw / "epss" / f"epss_scores-{pd.Timestamp(day):%Y-%m-%d}.csv.gz"


def snapshot_dates(raw):
    return [pd.Timestamp(p.name.removeprefix("epss_scores-").removesuffix(".csv.gz"))
            for p in sorted((raw / "epss").glob("epss_scores-*.csv.gz"))]


def epss_at_prediction(rows, raw):
    """Each row's EPSS score in the snapshot of its pred_date (NaN when EPSS had not scored it yet).

    Snapshot dates come from the file names, so a replaced day (2024-12-02 for 2024-12-01) is used as is.
    """
    out = pd.Series(np.nan, index=rows.index, dtype=float)
    for day, group in rows.groupby("pred_date"):
        _, scores = read_epss_file(snapshot_file(raw, day))
        out[group.index] = group["cve_id"].map(scores.set_index("cve_id")["epss"]).to_numpy()
    return out


def main():
    from ml import metrics, pipeline
    data = pipeline.load()
    results = pipeline.baseline_results(data)
    print(f"Test: {len(data['test']):,} CVEs, {int(data['test']['label'].sum())} positives; "
          f"EPSS had no score yet on the prediction date for {data['epss_missing']:,}")
    print(metrics.table(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
