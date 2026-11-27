"""S6-T5: LightGBM training on the synthetic table: tuned on time folds, calibrated, saved, reproducible."""
import json

import numpy as np
import pytest

from ml import metrics, model, train
from tests.ml_synth import AS_OF, cve_table, write_epss_raw

SMALL = [{"num_leaves": 7, "min_child_samples": 20, "scale_pos_weight": 1},
         {"num_leaves": 7, "min_child_samples": 20, "scale_pos_weight": 25}]


@pytest.fixture(scope="module")
def folders(tmp_path_factory):
    root = tmp_path_factory.mktemp("ml")
    table = cve_table()
    (root / "processed").mkdir()
    table.to_parquet(root / "processed" / "cves.parquet", index=False)
    write_epss_raw(root / "raw", table)
    return root


@pytest.fixture(scope="module")
def trained(folders):
    return train.run(folders / "processed", folders / "raw", folders / "models", settings=SMALL, log=lambda *_: None, as_of=AS_OF)


def test_grid_covers_class_weights():
    assert {g["scale_pos_weight"] for g in model.grid()} == {1, 25}
    assert len(model.grid()) == 12


def test_model_is_saved_with_version_and_dates(trained, folders):
    report, _, _ = trained
    assert (folders / "models" / "crq_model.txt").is_file()
    train.save_report(report, folders / "models")
    saved = json.loads((folders / "models" / "metrics.json").read_text())
    assert saved["model_version"] == model.MODEL_VERSION
    assert saved["dates"]["train_end"] == "2023-07-01" and saved["dates"]["test_end"] == "2025-11-27"
    assert len(saved["tuning"]) == 2 and saved["settings"] in SMALL


def test_model_learns_and_gives_probabilities(trained):
    report, data, _ = trained
    ours = report["results"]["CRQ model (LightGBM)"]
    assert ours["pr_auc"] > 3 * ours["positive_rate"]
    assert set(report["results"]) == {"CRQ model (LightGBM)", "CVSS only", "Logistic regression", "EPSS (on prediction date)"}
    assert ((data["model_probability"] >= 0) & (data["model_probability"] <= 1)).all()


def test_calibrator_maps_scores_to_probabilities():
    raw = np.r_[np.full(900, -3.0), np.full(100, 2.0)]
    y = np.r_[np.zeros(890), np.ones(10), np.zeros(10), np.ones(90)]
    calibrated = model.Calibrator.fit(raw, y)
    assert calibrated(np.array([-3.0]))[0] == pytest.approx(10 / 900, abs=0.01)
    assert calibrated(np.array([2.0]))[0] == pytest.approx(0.9, abs=0.02)


def test_training_is_reproducible(folders, trained):
    again, _, _ = train.run(folders / "processed", folders / "raw", folders / "models2", settings=SMALL, log=lambda *_: None, as_of=AS_OF)
    first = trained[0]["results"]["CRQ model (LightGBM)"]
    assert again["results"]["CRQ model (LightGBM)"] == first


def test_evaluate_command_prints_the_table(trained, capsys):
    print(metrics.table(trained[0]["results"]))
    assert "| CRQ model (LightGBM) |" in capsys.readouterr().out


def test_deployed_score_list_for_crq(trained, folders):
    import gzip
    report, data, _ = trained
    assert report["deployed"]["uses_n_references"] is False
    with gzip.open(folders / "models" / train.SCORES_FILE, "rt") as handle:
        lines = handle.read().splitlines()
    assert lines[0].startswith("#version:crq-exploit-v1-deploy") and lines[1] == "cve_id,probability,in_range"
    assert len(lines) - 2 == len(data["cves"]) == report["deployed"]["scored_cves"]
    assert all(0 <= float(line.split(",")[1]) <= 1 for line in lines[2:])
