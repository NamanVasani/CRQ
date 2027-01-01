"""Action Plan: the 2-3 habits that take the most off the ₹ figure stand right after "Today", with honest ₹ figures."""
from app.customer.actions import LEFT_OUT_NOTE, best_habits
from tests.test_isolation import two_orgs  # noqa: F401  (pytest fixture)


def h(key, saved=0.0):
    return {"key": key, "saved_inr": saved}


FIXES = [{"key": f"update:{n}", "asset_id": n, "saved_inr": 9.0} for n in (1, 2, 3)]


def test_the_biggest_real_savings_first_and_never_more_than_three():
    tasks = FIXES + [h("control:mfa", 5), h("control:edr", 50), h("control:patching", 20), h("control:training", 1), h("habit:wifi")]
    assert best_habits(tasks, 3, False) == ["control:edr", "control:patching", "control:mfa"]


def test_a_habit_without_a_saving_is_not_called_best_value():
    assert best_habits(FIXES + [h("control:mfa"), h("control:edr", 50), h("habit:wifi")], 3, False) == ["control:edr"]
    assert best_habits(FIXES + [h("control:mfa"), h("habit:wifi")], 3, False) == []


def test_without_business_details():
    tasks = FIXES + [h("control:patching", 20), h("control:edr", 5), h("control:mfa"), h("control:offline_backups"), h("control:training")]
    assert best_habits(tasks, 3, True) == ["control:patching", "control:mfa", "control:offline_backups"]
    assert best_habits(FIXES + [h("control:training"), h("habit:wifi")], 3, True) == ["control:training"]


def test_habits_that_are_already_in_today_are_not_repeated():
    tasks = FIXES[:1] + [h("control:edr", 50), h("control:mfa", 40), h("control:patching", 30), h("control:training", 20)]
    assert best_habits(tasks, 3, False) == ["control:patching"]
    assert best_habits(tasks[1:], 3, False) == []


def plan(client):
    return client.get("/api/v2/actions").json()


def figure(client):
    return client.get("/api/v2/summary").json()["expected_loss"]


def test_the_saving_is_the_real_drop_and_details_bring_it(two_orgs):  # noqa: F811
    owner, _ = two_orgs
    now = plan(owner)
    left_out = owner.get("/api/v2/summary").json()["figure"]["left_out"]
    tasks = {t["key"]: t for t in now["tasks"]}
    assert 1 <= len(now["best_habits"]) <= 3 and not set(now["best_habits"]) & {t["key"] for t in now["tasks"][:now["today"]]}
    if left_out:
        assert tasks["control:mfa"]["saving_note"] == LEFT_OUT_NOTE and tasks["control:mfa"]["needs_details"]
    assert owner.put("/api/v2/profile", json={"sector": "retail", "employees": 20, "turnover_inr": 30_000_000}).status == 200
    now = plan(owner)
    tasks = {t["key"]: t for t in now["tasks"]}
    assert len(now["best_habits"]) == 3
    for key in now["best_habits"]:
        before = figure(owner)
        assert tasks[key]["saved_inr"] > 0 and "needs_details" not in tasks[key]
        assert owner.put("/api/v2/actions/done", json={"key": key, "done": True}).status == 200
        assert round(before - figure(owner)) == round(tasks[key]["saved_inr"])
        assert key not in plan(owner)["best_habits"]
        assert owner.put("/api/v2/actions/done", json={"key": key, "done": False}).status == 200


def test_no_systems_no_best_value_habits(two_orgs):  # noqa: F811
    owner, _ = two_orgs
    for asset in owner.get("/api/inventory").json()["assets"]:
        owner.delete(f"/api/inventory/assets/{asset['id']}")
    assert plan(owner)["best_habits"] == []
