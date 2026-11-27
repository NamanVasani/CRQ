"""Time-based split for the Stage 6 model (S6-T3): train on older CVEs, test on the newest.

    train: published MODEL_START .. test_start - N days - 1 day
    gap:   N days, not used (see below)
    test:  published test_start .. as_of - N days

Why the gap? A training CVE's label is only known N days after it is published. A model
"deployed" on test_start could only have learned from CVEs whose N days were over by then.
Without the gap, training labels would come from KEV entries added during the test period.

Why must the test end N days before as_of? A CVE published later has not had N days to reach
KEV yet, so it would wrongly count as "not exploited".
"""
import pandas as pd

from ml.labels import MODEL_START, N_DAYS, STATUS_USED

TEST_START = pd.Timestamp("2024-07-01")


def split_dates(as_of, n_days=N_DAYS, test_start=TEST_START):
    as_of, test_start = pd.Timestamp(as_of), pd.Timestamp(test_start)
    train_end = test_start - pd.Timedelta(days=n_days + 1)
    test_end = as_of - pd.Timedelta(days=n_days)
    if not MODEL_START < train_end < test_start <= test_end:
        raise ValueError(f"no room for a time split: train {MODEL_START:%Y-%m-%d}..{train_end:%Y-%m-%d}, "
                         f"test {test_start:%Y-%m-%d}..{test_end:%Y-%m-%d}")
    return {"train_start": MODEL_START, "train_end": train_end, "test_start": test_start, "test_end": test_end,
            "as_of": as_of, "n_days": n_days}


def make_split(labelled, as_of, n_days=N_DAYS, test_start=TEST_START):
    """(train rows, test rows, dates). Only usable rows (label_status == "used"), sorted by publication."""
    dates = split_dates(as_of, n_days, test_start)
    used = labelled[labelled["label_status"] == STATUS_USED].sort_values(["published", "cve_id"])
    when = used["published"]
    train = used[(when >= dates["train_start"]) & (when <= dates["train_end"])]
    test = used[(when >= dates["test_start"]) & (when <= dates["test_end"])]
    return train, test, dates


def deploy_rows(labelled, as_of, n_days=N_DAYS):
    """Rows for the model CRQ uses: every usable CVE whose N days are over (the newest knowledge)."""
    used = labelled[labelled["label_status"] == STATUS_USED].sort_values(["published", "cve_id"])
    return used[used["published"] <= pd.Timestamp(as_of) - pd.Timedelta(days=n_days)]


def time_folds(published, n_folds=3):
    """Expanding-window folds inside the training rows, in time order: [(fit index, check index), ...].

    The rows are cut into n_folds + 1 equal time-ordered blocks; fold k fits on blocks 0..k and
    checks on block k+1. Never a random shuffle.
    """
    order = published.sort_values(kind="stable").index
    blocks = [order[i * len(order) // (n_folds + 1):(i + 1) * len(order) // (n_folds + 1)] for i in range(n_folds + 1)]
    return [(order[:sum(len(b) for b in blocks[:k + 1])], blocks[k + 1]) for k in range(n_folds)]


def describe(train, test, dates):
    def part(rows):
        return {"rows": len(rows), "positives": int(rows["label"].sum()),
                "from": f"{rows['published'].min():%Y-%m-%d}" if len(rows) else None,
                "to": f"{rows['published'].max():%Y-%m-%d}" if len(rows) else None}
    return {"dates": {k: (f"{v:%Y-%m-%d}" if isinstance(v, pd.Timestamp) else v) for k, v in dates.items()},
            "train": part(train), "test": part(test)}
