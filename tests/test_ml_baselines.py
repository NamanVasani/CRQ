"""S6-T4: the metrics and the three baselines (CVSS only, logistic regression, EPSS on the prediction date)."""
import numpy as np
import pandas as pd
import pytest

from ml import baselines, metrics, pipeline
from tests.ml_synth import AS_OF, cve_table, write_epss_raw


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    root = tmp_path_factory.mktemp("ml")
    table = cve_table()
    (root / "processed").mkdir()
    table.to_parquet(root / "processed" / "cves.parquet", index=False)
    write_epss_raw(root / "raw", table)
    return pipeline.load(root / "processed", root / "raw", as_of=AS_OF)


def test_top_k_shares_ties_fairly():
    y, score = [1, 0, 0, 1], [0.5, 0.5, 0.5, 0.5]
    assert metrics.top_k_hits(y, score, 2) == pytest.approx(1.0)   # 2 of 4 tied, half of the 2 positives
    assert metrics.top_k_hits([1, 0, 0], [0.9, 0.1, 0.2], 1) == 1.0


def test_metrics_by_hand():
    y = np.array([1, 0, 0, 0, 1] + [0] * 95)
    perfect = metrics.evaluate(y, y.astype(float))
    assert perfect["pr_auc"] == 1.0 and perfect["roc_auc"] == 1.0 and perfect["recall@100"] == 1.0
    assert perfect["recall@top1pct"] == 0.5 and perfect["precision@top1pct"] == 1.0
    assert metrics.evaluate(y, np.zeros(100))["pr_auc"] == pytest.approx(0.02)   # no skill = positive rate
    assert "accuracy" not in perfect


def test_epss_baseline_uses_the_prediction_date_score_not_today(data):
    test = data["test"].head(20)
    scores = baselines.epss_at_prediction(test, data["raw"])
    for (_, row), score in zip(test.iterrows(), scores):
        _, snap = baselines.read_epss_file(baselines.snapshot_file(data["raw"], row["pred_date"]))
        assert score == pytest.approx(snap.set_index("cve_id")["epss"][row["cve_id"]])
    assert not np.allclose(scores.to_numpy(), test["epss_latest"].to_numpy())


def test_baseline_table_has_all_three_and_they_beat_chance(data):
    results = pipeline.baseline_results(data)
    assert set(results) == {"CVSS only", "Logistic regression", "EPSS (on prediction date)"}
    for name, result in results.items():
        assert result["pr_auc"] > result["positive_rate"], name
    text = metrics.table(results)
    assert "| EPSS (on prediction date) |" in text and "PR-AUC" in text
    assert data["epss_missing"] >= 0
