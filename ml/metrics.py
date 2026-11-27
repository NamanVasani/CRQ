"""Honest metrics for a rare-positive problem (S6-T4 onward).

Accuracy is never used: with about 2 positives in 1,000 CVEs, always saying "no" is 99.8% accurate.

- PR-AUC (average precision): how well the model ranks the rare positives at the top. A random
  guess scores about the positive rate (here about 0.002); 1.0 is perfect.
- ROC-AUC: chance a random positive is ranked above a random negative (0.5 = coin flip).
- recall@k: of all positives, the share found in the model's top k CVEs.
- precision@k: of the top k CVEs, the share that are positives.
- Brier score: mean squared error of the probabilities (lower is better; only fair for calibrated scores).

Ties (EPSS gives many CVEs the same score) are shared out fairly: tied CVEs at the cut-off count
in proportion, as if ties were broken at random, so no model gains from the row order.
"""
import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

TOP_K = (100, 1000)


def top_k_hits(y, score, k):
    """Expected positives among the top k when tied scores are broken at random."""
    y, score = np.asarray(y, dtype=float), np.asarray(score, dtype=float)
    k = min(k, len(y))
    if k == 0:
        return 0.0
    cut = np.sort(score)[::-1][k - 1]
    above, tied = score > cut, score == cut
    return float(y[above].sum() + y[tied].sum() * (k - above.sum()) / tied.sum())


def evaluate(y, score, calibrated=True):
    y, score = np.asarray(y, dtype=int), np.nan_to_num(np.asarray(score, dtype=float), nan=0.0)
    positives = int(y.sum())
    out = {"rows": len(y), "positives": positives, "positive_rate": positives / len(y) if len(y) else 0.0,
           "pr_auc": float(average_precision_score(y, score)) if positives else None,
           "roc_auc": float(roc_auc_score(y, score)) if 0 < positives < len(y) else None,
           "brier": float(brier_score_loss(y, np.clip(score, 0, 1))) if calibrated else None}
    one_percent = max(1, len(y) // 100)
    for k in (*TOP_K, one_percent):
        name = "top1pct" if k == one_percent else str(k)
        hits = top_k_hits(y, score, k)
        out[f"recall@{name}"] = hits / positives if positives else None
        out[f"precision@{name}"] = hits / min(k, len(y))
    out["top1pct_k"] = one_percent
    return out


def bootstrap_pr_auc(y, score, n=200, seed=42):
    """95% range of PR-AUC from resampling the test CVEs (shows how much luck is in the number)."""
    y, score = np.asarray(y, dtype=int), np.nan_to_num(np.asarray(score, dtype=float), nan=0.0)
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(n):
        pick = rng.integers(0, len(y), len(y))
        if y[pick].sum():
            values.append(average_precision_score(y[pick], score[pick]))
    return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]


COLUMNS = [("pr_auc", "PR-AUC"), ("roc_auc", "ROC-AUC"), ("recall@100", "Recall@100"), ("recall@1000", "Recall@1000"),
           ("recall@top1pct", "Recall@top 1%"), ("precision@100", "Precision@100"), ("brier", "Brier")]


def table(results):
    """Markdown table: one row per model ({name: metrics})."""
    lines = ["| Model | " + " | ".join(title for _, title in COLUMNS) + " |",
             "|---|" + "---:|" * len(COLUMNS)]
    for name, metrics in results.items():
        cells = ["—" if metrics.get(key) is None else f"{metrics[key]:.3f}" for key, _ in COLUMNS]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)
