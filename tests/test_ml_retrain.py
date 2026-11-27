"""S6-T8: one command rebuilds everything, and a rebuild reproduces the saved metrics."""
import copy
import json

from ml import train
from tests.test_ml_train import SMALL, folders, trained  # noqa: F401  (shared fixtures)
from tests.ml_synth import AS_OF


def test_rebuild_reproduces_the_saved_metrics(trained, folders):  # noqa: F811
    reference = json.loads(json.dumps(trained[0], default=str))
    again, _, _ = train.run(folders / "processed", folders / "raw", folders / "models3", settings=SMALL,
                            log=lambda *_: None, as_of=AS_OF)
    rows = train.compare(reference, again)
    assert rows and all(ok for *_, ok in rows)


def test_a_moved_metric_is_reported(trained):  # noqa: F811
    reference = copy.deepcopy(trained[0])
    reference["results"]["CRQ model (LightGBM)"]["pr_auc"] += 0.05
    bad = [row for row in train.compare(reference, trained[0]) if not row[4]]
    assert [(name, key) for name, key, *_ in bad] == [("CRQ model (LightGBM)", "pr_auc")]


def test_one_command_rebuilds_dataset_then_trains_then_checks(trained, tmp_path, monkeypatch, capsys):  # noqa: F811
    calls = []
    monkeypatch.setattr(train.build_dataset, "build", lambda raw, out: calls.append("dataset") or {})
    monkeypatch.setattr(train.build_dataset, "report", lambda stats: "built")
    monkeypatch.setattr(train, "run", lambda *a, **k: (calls.append("train") or trained[0], None, None))
    monkeypatch.setattr(train, "MODELS", tmp_path)
    (tmp_path / "metrics.json").write_text(json.dumps(trained[0], default=str))
    monkeypatch.setattr(train, "save_report", lambda report, out=None: calls.append("save"))
    assert train.main([]) == 0
    assert calls == ["dataset", "train", "save"]
    assert "Reproduced: all" in capsys.readouterr().out
    calls.clear()
    assert train.main(["--reuse-dataset"]) == 0 and calls == ["train", "save"]
