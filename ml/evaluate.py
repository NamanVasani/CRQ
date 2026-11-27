"""Honest evaluation of the Stage 6 model (S6-T6): uncertainty, calibration, SHAP, ablation.

- Bootstrap: resample the test CVEs 1,000 times to see how much of a PR-AUC is luck, and how
  often our model beats EPSS on the same resample (paired bootstrap).
- Calibration: group test CVEs by predicted probability; in each group compare the mean
  prediction with how many really reached KEV. A calibrated model sits on the diagonal.
- SHAP: LightGBM's own TreeSHAP values (pred_contrib) show which features push a prediction up
  or down; we average their size over a sample of test CVEs.
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from sklearn.metrics import average_precision_score  # noqa: E402

from ml.features import SEED  # noqa: E402


def paired_bootstrap(y, ours, theirs, n=1000, seed=SEED):
    """95% ranges of both PR-AUCs and of the difference, plus how often ours wins."""
    y = np.asarray(y, dtype=int)
    rng = np.random.default_rng(seed)
    a_all, b_all = [], []
    for _ in range(n):
        pick = rng.integers(0, len(y), len(y))
        if y[pick].sum() == 0:
            continue
        a_all.append(average_precision_score(y[pick], ours[pick]))
        b_all.append(average_precision_score(y[pick], theirs[pick]))
    a, b = np.array(a_all), np.array(b_all)

    def range95(values):
        return [round(float(np.percentile(values, 2.5)), 4), round(float(np.percentile(values, 97.5)), 4)]
    return {"ours": range95(a), "theirs": range95(b), "difference": range95(a - b),
            "share_ours_better": round(float((a > b).mean()), 3), "resamples": len(a)}


def calibration_bins(y, probability, bins=8):
    """Equal-size groups by predicted probability: [{"mean_predicted", "observed", "rows"}, ...]."""
    y, probability = np.asarray(y, dtype=float), np.asarray(probability, dtype=float)
    order = np.argsort(probability, kind="stable")
    out = []
    for chunk in np.array_split(order, bins):
        if len(chunk):
            out.append({"mean_predicted": float(probability[chunk].mean()), "observed": float(y[chunk].mean()),
                        "rows": int(len(chunk)), "positives": int(y[chunk].sum())})
    return out


def top_group_calibration(y, probability, threshold=0.01):
    """The few CVEs the model gives at least `threshold`: predicted vs observed rate."""
    y, probability = np.asarray(y, dtype=float), np.asarray(probability, dtype=float)
    pick = probability >= threshold
    return {"threshold": threshold, "rows": int(pick.sum()), "positives": int(y[pick].sum()),
            "mean_predicted": float(probability[pick].mean()) if pick.any() else None,
            "observed": float(y[pick].mean()) if pick.any() else None}


def plot_calibration(groups, path, title="Calibration on the test period"):
    fig, ax = plt.subplots(figsize=(5, 5))
    top = max(max(g["mean_predicted"] for g in groups), max(g["observed"] for g in groups)) * 1.1 or 1
    ax.plot([0, top], [0, top], linestyle="--", color="grey", label="perfectly calibrated")
    ax.plot([g["mean_predicted"] for g in groups], [g["observed"] for g in groups], marker="o", label="CRQ model")
    ax.set_xlabel("predicted chance of KEV within 365 days")
    ax.set_ylabel("share that really reached KEV")
    ax.set_title(title)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def shap_importance(model, X, names, sample=3000, top=15, seed=SEED):
    """Mean |SHAP| per feature over a random sample of rows, biggest first."""
    rng = np.random.default_rng(seed)
    rows = np.sort(rng.choice(X.shape[0], size=min(sample, X.shape[0]), replace=False))
    contrib = model.predict(X[rows].toarray() if hasattr(X, "toarray") else X[rows], pred_contrib=True)
    values = np.abs(np.asarray(contrib)[:, :-1]).mean(axis=0)   # last column is the bias
    order = np.argsort(-values, kind="stable")[:top]
    return [{"feature": names[i], "mean_abs_shap": round(float(values[i]), 5)} for i in order]
