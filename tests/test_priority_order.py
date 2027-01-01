"""The ONE priority order for systems (app.customer.priority), shared by My Business, the Dashboard and the Action Plan."""
from sqlalchemy.orm import Session

from app.customer import actions, priority, summary
from app.inventory.editing import list_inventory

ATTACKED = {"status": "problems", "kev": 1}
EOL = {"status": "out_of_support"}
UPDATE = {"status": "problems", "software": [{"epss_max": 0.02}]}
UPDATE_LIKELY = {"status": "problems", "software": [{"epss_max": 0.6}]}
VERSION = {"status": "version_needed"}
CANT = {"status": "cant_check"}
OK = {"status": "checked_ok"}


def order(rows):
    return [name for name, *_ in sorted(rows, key=lambda r: priority.sort_key(r[1], r[2], r[0]))]


def test_example_order_from_naman():
    rows = [("low-ok", "low", OK), ("high-ok", "high", OK), ("med-ok", "medium", OK), ("low-att", "low", ATTACKED),
            ("med-upd", "medium", UPDATE), ("high-upd", "high", UPDATE), ("med-att", "medium", ATTACKED),
            ("high-eol", "high", EOL), ("high-att", "high", ATTACKED)]
    assert order(rows) == ["high-att", "high-eol", "high-upd", "med-att", "med-upd", "low-att", "high-ok", "med-ok", "low-ok"]


def test_severity_inside_a_group():
    rows = [("ok", "high", OK), ("cant", "high", CANT), ("ver", "high", VERSION), ("upd", "high", UPDATE),
            ("eol", "high", EOL), ("att", "high", ATTACKED)]
    assert order(rows) == ["att", "eol", "upd", "ver", "cant", "ok"]


def test_critical_is_in_the_high_group_and_above_high():
    assert order([("h", "high", UPDATE), ("c", "critical", UPDATE)]) == ["c", "h"]
    assert order([("c", "critical", UPDATE), ("h", "high", ATTACKED)]) == ["h", "c"]   # severity first in the group
    assert order([("m", "medium", ATTACKED), ("c", "critical", CANT)]) == ["c", "m"]


def test_ok_drops_below_every_problem_whatever_the_importance():
    assert order([("crit-ok", "critical", OK), ("low-cant", "low", CANT)]) == ["low-cant", "crit-ok"]
    assert priority.severity({"status": "managed"}) == 5


def test_higher_epss_first_among_updates():
    assert order([("a", "high", UPDATE), ("b", "high", UPDATE_LIKELY)]) == ["b", "a"]


def test_dos_only_kev_is_not_attacked_now():
    assert priority.severity({"status": "problems", "kev": 0, "dos_kev": 1}) == 2


def test_my_business_dashboard_and_action_plan_agree(stored_db):
    with Session(stored_db) as db:
        ids = priority.ordered_ids(db, 1)
        assert [a["id"] for a in list_inventory(db, 1)] == ids
        data = summary.summary(db, 1)
        assert [row["id"] for row in data["systems"]] == ids
        plan = actions.action_plan(db, 1)
        real = [t for t in plan["tasks"] if t.get("asset_id") in ids and not actions.is_chore(t)]
        chores = [t for t in plan["tasks"] if t.get("asset_id") in ids and actions.is_chore(t)]
        for group in (real, chores):   # chores ("find the version") come after every real fix, in the same system order
            places = [ids.index(t["asset_id"]) for t in group]
            assert places == sorted(places)
        assert data["quickest_fix"]["key"] == plan["tasks"][0]["key"]
