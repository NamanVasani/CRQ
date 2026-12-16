"""S4-T4: assessments are frozen snapshots: same inputs + same seed → same results; old ones never change."""
import json
import math

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

import app.api.assessments as assessments_api
import app.api.inventory as inventory_api
import app.api.risk as risk_api
from app.db.models import Assessment, FrozenSnapshotError
from app.risk import snapshot
from tests.fake_request import OWNER


def body(response):
    return response.status_code, json.loads(response.body)


def create(data=None):
    status, result = body(assessments_api.create_assessment(OWNER, data or {}))
    assert status == 201, result
    return result


def test_snapshot_stores_everything_needed_to_explain_and_repeat_it(stored_db):
    saved = create()
    assert saved["seed"] == 1 and saved["iterations"] == 10_000
    assert saved["model_version"] == "crq-engine-v5 (lambda-v3, scenarios-v3, controls-v1, shared-v1)"
    assert len(saved["input_hash"]) == 64 and saved["input_hash"] == snapshot.input_hash(saved["inputs"])
    assert set(saved["data_dates"]) == {"feeds", "cve_intel_updated", "findings_data_date"}
    assert saved["data_dates"]["feeds"]["epss"]   # when the threat data was last downloaded
    assert len(saved["inputs"]["assets"]) == 11 and saved["inputs"]["intel"]
    results = saved["results"]
    assert math.isclose(results["total"]["ale"], results["cve"]["ale"] + results["scenarios"]["total"]["ale"], abs_tol=0.02)


def test_snapshot_same_inputs_and_seed_give_the_same_results(stored_db):
    first, second = create(), create()
    assert first["id"] != second["id"]                  # a new run is a new snapshot
    assert first["input_hash"] == second["input_hash"]
    assert first["results"] == second["results"]
    other_seed = create({"seed": 2})
    assert other_seed["input_hash"] == first["input_hash"] and other_seed["results"] != first["results"]


def test_snapshot_rerun_from_its_own_inputs_matches(stored_db):
    saved = create()
    risk_api.set_controls(OWNER, {"answers": {"patching": True}})   # the live inputs change afterwards …
    check = assessments_api.verify(OWNER, saved["id"])
    assert check == {"id": saved["id"], "reproducible": True, "same_model_version": True,
                     "model_version": snapshot.MODEL_VERSION, "current_model_version": snapshot.MODEL_VERSION}


def test_snapshot_old_results_never_change_when_inputs_change(stored_db):
    old = create()
    risk_api.set_controls(OWNER, {"answers": {"patching": True}})
    inventory_api.remove_asset(OWNER, "EIS-WEB-01")
    new = create()
    assert new["input_hash"] != old["input_hash"] and new["total"]["ale"] < old["total"]["ale"]
    assert assessments_api.assessment(OWNER, old["id"]) == {k: v for k, v in old.items() if k != "ok"}   # untouched, every field
    history = assessments_api.assessments(OWNER)["assessments"]
    assert [row["id"] for row in history] == [new["id"], old["id"]]  # newest first: "last month vs now"


def test_snapshot_cannot_be_edited_or_deleted(stored_db):
    saved = create()
    with Session(stored_db) as db:
        row = db.get(Assessment, saved["id"])
        row.results = "{}"
        with pytest.raises(FrozenSnapshotError):
            db.commit()
        db.rollback()
        db.delete(db.get(Assessment, saved["id"]))
        with pytest.raises(FrozenSnapshotError):
            db.commit()
    with stored_db.connect() as conn:   # the database refuses too, even without the app
        with pytest.raises(Exception, match="frozen"):
            conn.execute(text("UPDATE assessments SET results = '{}'"))
    assert assessments_api.assessment(OWNER, saved["id"])["results"] == saved["results"]


def test_snapshot_options_are_checked(stored_db):
    for bad in ({"seed": -1}, {"seed": "x"}, {"seed": True}, {"iterations": 5}, {"iterations": 10**7}):
        assert body(assessments_api.create_assessment(OWNER, bad))[0] == 422, bad
    assert body(assessments_api.assessment(OWNER, 999))[0] == 404
    assert body(assessments_api.verify(OWNER, 999))[0] == 404


def test_snapshot_keeps_possibly_and_hand_typed_labels():
    inputs = {"assets": [{"id": "A", "name": "A", "criticality_tier": "high", "internet_facing": False,
                          "loss_low_inr": 1e5, "loss_likely_inr": 2e5, "loss_high_inr": 5e5,
                          "lambda_override": None, "lambda_override_reason": None,
                          "cves": {"CVE-1": "possibly_affected", "CVE-2": "hand-typed"}}],
              "intel": {"CVE-1": {"epss": 0.4, "cvss": 7.0, "kev": False}, "CVE-2": {"epss": 0.0, "cvss": None, "kev": False}},
              "scenarios": {}, "controls": {}}
    result = snapshot.run(inputs)
    assert math.isclose(result["assets"][0]["lambda"], 0.02 * 0.6 * 0.2)   # possibly counts half (S4-T1)
    assert snapshot.run(inputs) == result
