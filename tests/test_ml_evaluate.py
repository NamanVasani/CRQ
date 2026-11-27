"""S6-T6: honest evaluation parts (bootstrap vs EPSS, calibration, SHAP, ablation)."""
import numpy as np

from ml import evaluate
from tests.test_ml_train import folders, trained  # noqa: F401  (shared fixtures)


def test_paired_bootstrap_by_hand():
    y = np.array([1, 0] * 50)
    result = evaluate.paired_bootstrap(y, y.astype(float), np.zeros(100), n=50)
    assert result["share_ours_better"] == 1.0 and result["difference"][0] > 0


def test_calibration_bins_by_hand():
    groups = evaluate.calibration_bins([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9], bins=2)
    assert [g["observed"] for g in groups] == [0.0, 1.0]
    assert abs(groups[1]["mean_predicted"] - 0.85) < 1e-9


def test_report_has_the_honest_evaluation(trained, folders):  # noqa: F811
    report, _, _ = trained
    evaluation = report["evaluation"]
    assert set(evaluation) == {"pr_auc_vs_epss", "calibration_bins", "top_group_calibration",
                               "shap_top_features", "without_n_references"}
    assert 0 <= evaluation["pr_auc_vs_epss"]["share_ours_better"] <= 1
    assert sum(g["rows"] for g in evaluation["calibration_bins"]) == report["results"]["CRQ model (LightGBM)"]["rows"]
    assert len(evaluation["shap_top_features"]) == 15
    assert evaluation["without_n_references"]["pr_auc"] is not None
    assert (folders / "models" / "calibration.png").stat().st_size > 1000
