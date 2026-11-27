"""The main Stage 6 model: LightGBM with class-imbalance handling, tuned by time-ordered folds (S6-T5).

- Class imbalance: `scale_pos_weight` (how much more a positive counts than a negative) is part of
  the tuning grid, so the folds decide whether up-weighting the rare positives helps.
- Tuning: every setting in PARAM_GRID is fitted on older blocks of the training rows and checked on
  the next newer block (ml.split.time_folds), judged by PR-AUC. Never a random shuffle.
- Calibration: the raw LightGBM score is turned into a probability by Platt scaling (a 2-number
  logistic fit) learned on the out-of-fold predictions of the chosen setting, so "30%" means about 30%.
- Reproducible: fixed seeds, LightGBM's deterministic mode and a fixed thread count.
"""
import itertools

import lightgbm as lgb
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score

from ml.features import SEED
from ml.split import time_folds

MODEL_VERSION = "crq-exploit-v1"
BASE_PARAMS = {"objective": "binary", "learning_rate": 0.05, "n_estimators": 300, "subsample": 0.8,
               "subsample_freq": 1, "colsample_bytree": 0.5, "reg_lambda": 1.0, "random_state": SEED,
               "deterministic": True, "force_row_wise": True, "n_jobs": 4, "verbose": -1}
PARAM_GRID = {"num_leaves": [7, 15, 31], "min_child_samples": [20, 100], "scale_pos_weight": [1, 25]}


def grid():
    keys = sorted(PARAM_GRID)
    return [dict(zip(keys, values)) for values in itertools.product(*(PARAM_GRID[k] for k in keys))]


def fit(X, y, params):
    return lgb.LGBMClassifier(**BASE_PARAMS, **params).fit(X, y)


def raw_score(model, X):
    """LightGBM's raw (log-odds) score, the input to calibration."""
    return model.predict(X, raw_score=True)


def tune(X, y, published, settings=None):
    """Try every setting on time-ordered folds. Returns (best setting, results table, out-of-fold raw scores)."""
    folds = time_folds(published.reset_index(drop=True))
    rows, best, best_oof = [], None, None
    for params in settings or grid():
        oof = np.full(len(y), np.nan)
        scores = []
        for fit_idx, check_idx in folds:
            if y[fit_idx].sum() == 0 or y[check_idx].sum() == 0:
                continue
            model = fit(X[fit_idx], y[fit_idx], params)
            oof[check_idx] = raw_score(model, X[check_idx])
            scores.append(average_precision_score(y[check_idx], oof[check_idx]))
        mean = float(np.mean(scores)) if scores else 0.0
        rows.append({**params, "cv_pr_auc": round(mean, 4), "folds": len(scores)})
        if best is None or mean > best[1]:
            best, best_oof = (params, mean), oof
    return best[0], rows, best_oof


class Calibrator:
    """Platt scaling: probability = 1 / (1 + exp(-(a × raw + b)))."""

    def __init__(self, a=1.0, b=0.0):
        self.a, self.b = float(a), float(b)

    @classmethod
    def fit(cls, raw, y):
        keep = ~np.isnan(raw)
        lr = LogisticRegression(C=1e6, max_iter=1000).fit(raw[keep].reshape(-1, 1), y[keep])
        return cls(lr.coef_[0][0], lr.intercept_[0])

    def __call__(self, raw):
        return 1 / (1 + np.exp(-(self.a * np.asarray(raw) + self.b)))

    def to_dict(self):
        return {"method": "Platt scaling on out-of-fold scores", "a": round(self.a, 6), "b": round(self.b, 6)}


def train(X, y, published, settings=None):
    """Tune, calibrate and fit on all rows. Returns (model, calibrator, best setting, tuning table)."""
    best, rows, oof = tune(X, y, published, settings)
    calibrator = Calibrator.fit(oof, y)
    return fit(X, y, best), calibrator, best, rows
