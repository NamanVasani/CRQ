"""S6-T1: the label "added to KEV within N days of publication", and which CVEs may be used."""
import pandas as pd

from ml import labels
from tests.ml_synth import AS_OF, cve_table, snapshot_days


def row(cve, published, kev=None):
    return {"cve_id": cve, "published": pd.Timestamp(published), "kev_date_added": pd.Timestamp(kev) if kev else pd.NaT}


SNAPS = [pd.Timestamp("2022-01-01"), pd.Timestamp("2022-02-01"), pd.Timestamp("2023-01-01")]


def label_one(published, kev=None, n_days=365, as_of="2024-01-01"):
    frame = pd.DataFrame([row("CVE-X", published, kev)])
    return labels.add_label(frame, SNAPS, as_of, n_days).iloc[0]


def test_prediction_date_is_first_snapshot_on_or_after_publication():
    dates = labels.prediction_dates(pd.Series(pd.to_datetime(["2022-01-01", "2022-01-02", "2023-06-01"])), SNAPS)
    assert list(dates[:2]) == [pd.Timestamp("2022-01-01"), pd.Timestamp("2022-02-01")]
    assert pd.isna(dates[2])


def test_positive_only_within_n_days():
    assert label_one("2022-01-02", kev="2022-12-01").label == 1          # 333 days
    assert label_one("2022-01-02", kev="2023-01-10").label == 0          # 373 days > 365
    assert label_one("2022-01-02", kev="2022-03-01", n_days=30).label == 0  # 58 days > 30
    assert label_one("2022-01-02").label == 0


def test_already_in_kev_and_too_new_and_pre_kev_rows_are_left_out():
    assert label_one("2022-01-02", kev="2022-01-20").label_status == labels.STATUS_ALREADY_IN_KEV
    assert label_one("2022-01-02", kev="2022-02-01").label_status == labels.STATUS_USED   # same day as prediction
    assert label_one("2022-01-02", as_of="2022-12-01").label_status == labels.STATUS_TOO_NEW
    assert label_one("2021-05-01").label_status == labels.STATUS_BEFORE_KEV
    assert label_one("2023-02-01", as_of="2025-01-01").label_status == labels.STATUS_NO_SNAPSHOT


def test_summary_on_synthetic_table():
    labelled = labels.add_label(cve_table(), snapshot_days(), AS_OF)
    summary = labels.label_summary(labelled)
    assert summary["used"] == (labelled["label_status"] == labels.STATUS_USED).sum()
    assert 0 < summary["positive_rate"] < 0.2
    assert sum(summary["rows_by_status"].values()) == len(labelled)
