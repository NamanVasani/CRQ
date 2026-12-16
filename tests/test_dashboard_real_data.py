"""Real data only: with no business answers, every Dashboard figure comes from the owner's own systems."""
from sqlalchemy.orm import Session

from app.customer import actions, summary
from app.risk import scenarios as scenario_model
from app.risk.settings import write_setting
from app.risk.snapshot import collect_inputs, run


def test_no_profile_counts_only_the_owners_systems(stored_db):
    with Session(stored_db) as db:
        assert not scenario_model.counted(db, 1)
        data = summary.summary(db, 1)
        assert data["parts"]["other_risks"] == 0 and data["other_risks_total"] == 0
        assert data["expected_loss"] == data["parts"]["software_weaknesses"]
        assert data["biggest_risk"]["kind"] == "asset"
        assert all(row["kind"] != "other" for row in data["where"])
        inputs = collect_inputs(db, 1)
        assert inputs["scenarios_counted"] is False
        assert run(inputs)["scenarios"]["items"] == [] and run(inputs)["scenarios"]["total"]["ale"] == 0
        plan = actions.action_plan(db, 1)
        assert all(not task["key"].startswith("scenario") for task in plan["tasks"])


def test_owner_answers_turn_the_scenarios_on(stored_db):
    with Session(stored_db) as db:
        write_setting(db, 1, "profile:sector", "retail")
        db.commit()
        assert scenario_model.counted(db, 1)
        data = summary.summary(db, 1)
        assert data["parts"]["other_risks"] > 0


def test_old_saved_checks_still_count_their_scenarios():
    assert scenario_model.counted_keys({}) == list(scenario_model.SCENARIOS)
    assert scenario_model.counted_keys({"scenarios_counted": False}) == []
