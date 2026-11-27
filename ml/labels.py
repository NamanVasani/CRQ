"""The problem definition for the Stage 6 model (S6-T1): what counts as "exploited".

Label (yes/no): the CVE was added to CISA KEV within N days of its NVD publication date.

- N_DAYS = 365 is the proposed default (Naman confirms it, see ml/models/model_card.md).
- Prediction time: the model predicts on the first monthly EPSS snapshot on or after the CVE's
  publication date (so at most about a month after publication). That is also the date whose
  EPSS score we compare against (S6-T4), so both models get the same information date.
- CVEs already in KEV before the prediction date are left out: nothing is left to predict.
- CVEs published less than N days before the KEV catalogue date are left out: they have not had
  N days to reach KEV yet, so "not in KEV" would wrongly count as "not exploited".
- CVEs published before KEV existed (3 Nov 2021) are left out of training and testing: their
  "days to KEV" measures the catalogue's start, not attacker speed (S5 finding).
"""
import numpy as np
import pandas as pd

N_DAYS = 365
KEV_START = pd.Timestamp("2021-11-03")   # CISA published the KEV catalogue on 3 Nov 2021
MODEL_START = pd.Timestamp("2021-11-01")  # the first monthly EPSS snapshot that can see KEV

STATUS_USED = "used"
STATUS_ALREADY_IN_KEV = "already in KEV at prediction time"
STATUS_TOO_NEW = "too new: N days not over yet"
STATUS_BEFORE_KEV = "published before KEV existed"
STATUS_NO_SNAPSHOT = "no EPSS snapshot on or after publication"


def prediction_dates(published, snapshot_dates):
    """For each publication date: the first snapshot date on or after it (NaT when there is none)."""
    snaps = np.array(sorted(pd.to_datetime(list(snapshot_dates))), dtype="datetime64[ns]")
    pub = pd.to_datetime(published).to_numpy(dtype="datetime64[ns]")
    index = np.searchsorted(snaps, pub, side="left")
    out = np.full(len(pub), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    ok = index < len(snaps)
    out[ok] = snaps[index[ok]]
    return pd.Series(out, index=getattr(published, "index", None))


def add_label(frame, snapshot_dates, as_of, n_days=N_DAYS):
    """Add pred_date, label (0/1) and label_status to a copy of cves.parquet rows.

    as_of: the KEV catalogue date (the last day we know KEV for).
    Only rows with label_status == "used" may be used to train or test.
    """
    out = frame.copy()
    as_of = pd.Timestamp(as_of)
    out["pred_date"] = prediction_dates(out["published"], snapshot_dates).to_numpy()
    kev = pd.to_datetime(out["kev_date_added"])
    days = (kev - out["published"]).dt.days
    out["label"] = (kev.notna() & (days <= n_days)).astype(int)
    status = pd.Series(STATUS_USED, index=out.index, dtype=object)
    status[out["published"] < MODEL_START] = STATUS_BEFORE_KEV
    status[out["pred_date"].isna() & (status == STATUS_USED)] = STATUS_NO_SNAPSHOT
    status[(out["published"] + pd.Timedelta(days=n_days) > as_of) & (status == STATUS_USED)] = STATUS_TOO_NEW
    status[(kev < out["pred_date"]) & (status == STATUS_USED)] = STATUS_ALREADY_IN_KEV
    out["label_status"] = status
    return out


def label_summary(labelled):
    """{status: rows} plus positives among the used rows, for the model card."""
    used = labelled[labelled["label_status"] == STATUS_USED]
    return {"rows_by_status": labelled["label_status"].value_counts().to_dict(),
            "used": len(used), "positives": int(used["label"].sum()),
            "positive_rate": float(used["label"].mean()) if len(used) else 0.0}
