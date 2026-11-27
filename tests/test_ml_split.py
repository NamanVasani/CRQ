"""S6-T3: the time-based split never lets the model see the future."""
import pandas as pd
import pytest

from ml import labels, split
from tests.ml_synth import AS_OF, cve_table, snapshot_days


@pytest.fixture(scope="module")
def parts():
    labelled = labels.add_label(cve_table(), snapshot_days(), AS_OF)
    return (labelled, *split.make_split(labelled, AS_OF))


def test_split_dates_leave_an_n_day_gap_and_end_n_days_before_as_of():
    dates = split.split_dates("2026-11-27")
    assert dates["train_end"] == pd.Timestamp("2023-07-01")   # 2024 is a leap year
    assert dates["test_start"] == pd.Timestamp("2024-07-01")
    assert dates["test_end"] == pd.Timestamp("2025-11-27")
    assert (dates["test_start"] - dates["train_end"]).days == 366


def test_split_refuses_when_there_is_no_room():
    with pytest.raises(ValueError):
        split.split_dates("2025-01-01")


def test_every_training_row_is_older_and_its_label_was_known_before_the_test(parts):
    _, train, test, dates = parts
    assert train["published"].max() < test["published"].min()
    assert (train["published"] + pd.Timedelta(days=365) < dates["test_start"]).all()
    assert (test["published"] + pd.Timedelta(days=365) <= AS_OF).all()
    assert set(train["cve_id"]).isdisjoint(test["cve_id"])
    assert (train["label_status"] == labels.STATUS_USED).all() and (test["label_status"] == labels.STATUS_USED).all()
    assert train["label"].sum() > 0 and test["label"].sum() > 0


def test_deploy_rows_use_everything_whose_label_is_known(parts):
    labelled, train, test, _ = parts
    deploy = split.deploy_rows(labelled, AS_OF)
    assert set(train["cve_id"]) | set(test["cve_id"]) <= set(deploy["cve_id"])
    assert (deploy["published"] <= AS_OF - pd.Timedelta(days=365)).all()


def test_time_folds_always_check_on_later_rows(parts):
    _, train, _, _ = parts
    folds = split.time_folds(train["published"])
    assert len(folds) == 3
    for fit, check in folds:
        assert train.loc[fit, "published"].max() <= train.loc[check, "published"].min()
        assert set(fit).isdisjoint(check)
