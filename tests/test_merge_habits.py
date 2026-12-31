"""merge-habits: Security Habits merged into the Action Plan, Loss simulation removed (one menu of 6).

Cases: a fresh account lists every habit as a task; system tasks come first (shared priority), then habits; answers
saved before the change still show as done; Mark done on a habit lowers the Dashboard ₹ by the task's own figure and
Undo puts it back; one org never changes another; old #simulation / #habits links land on the Dashboard / Action Plan;
nothing (pages, reports, JS, tests) still points at the removed pages."""
import re
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.customer import actions, habits
from app.main import app
from tests.asgi_client import Client
from tests.test_fix_m2 import sign_up

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "app" / "web"
MENU = ["Dashboard", "My Business", "Action Plan", "Alerts", "Reports", "Settings"]


@pytest.fixture
def client(empty_db):
    return Client(app)


def plan(client):
    data = client.get("/api/v2/actions").json()
    assert data["ok"] is not False
    return data


def expected(client):
    return client.get("/api/v2/summary").json()["expected_loss"]


def test_menu_has_six_items_and_no_removed_pages():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    links = re.findall(r'<a class="nav-link" href="#(\w+)" data-page-link="\w+">([^<]+)', html)
    assert [name for _, name in links] == MENU
    for gone in ("page-simulation", "page-habits", "simulation.js", 'href="#habits"', 'href="#simulation"',
                 "Loss simulation", "Security Habits"):
        assert gone not in html


def test_fresh_account_lists_every_habit_and_says_add_systems(client):
    sign_up(client, "A", with_systems=False)
    data = plan(client)
    keys = {t["key"] for t in data["tasks"]}
    assert keys == {actions.habit_key(k) for k in habits.KINDS}   # all 16 habits, nothing else
    assert data["has_systems"] is False and data["done"] == []
    for task in data["tasks"]:
        assert task["task"] and task["why"] and len(task["steps"]) >= 3 and task["saved_inr"] == 0


def test_system_tasks_come_first_then_habits(client):
    sign_up(client, "A")
    rows = ["System name,Type,How important (low/medium/high/critical),Reachable from internet (yes/no),Person in charge,"
            "Loss if hit – low ₹,Loss if hit – likely ₹,Loss if hit – high ₹,Software maker,Software name,Version"]
    for number in range(50):
        rows.append(f"PC {number},desktop,{('low', 'medium', 'high')[number % 3]},no,Ravi,100000,300000,900000,"
                    f"Microsoft,Windows,{'10' if number % 2 else ''}")
    response = client.post("/api/inventory/import?filename=systems.csv", body="\n".join(rows).encode(),
                           headers={"content-type": "text/csv"})
    assert response.status == 200, response.body
    tasks = plan(client)["tasks"]
    kinds = ["habit" if t["key"].startswith(("control:", "habit:")) else "system" for t in tasks]
    assert "system" in kinds and "habit" in kinds
    assert kinds == sorted(kinds, key=lambda k: k != "system")   # every system task before every habit task
    # habits: the priced protections (bigger ₹ first) before the unpriced habits
    habit_savings = [t["saved_inr"] for t in tasks if t["key"].startswith(("control:", "habit:"))]
    assert habit_savings == sorted(habit_savings, reverse=True)


def test_answers_saved_before_the_change_show_as_done(stored_db):
    with Session(stored_db) as db:   # the old Security Habits page saved through habits.save
        habits.save(db, 1, {"offline_backups": True, "wifi": True, "leavers": False})
        db.commit()
        data = actions.action_plan(db, 1)
    done = {t["key"] for t in data["done"]}
    assert {"control:offline_backups", "habit:wifi"} <= done
    assert "habit:leavers" in {t["key"] for t in data["tasks"]}


def test_mark_habit_done_lowers_dashboard_by_the_promised_amount_and_undo_restores(client):
    sign_up(client, "A")
    before = expected(client)
    task = next(t for t in plan(client)["tasks"] if t["key"] == "control:mfa")
    assert task["saved_inr"] > 0
    assert client.put("/api/v2/actions/done", json={"key": "control:mfa", "done": True}).status == 200
    after = expected(client)
    drop = before - after
    assert abs(drop - task["saved_inr"]) <= 1, (before, after, task["saved_inr"])   # the Dashboard's own figure
    assert habits.KINDS["mfa"] == "control"
    assert client.get("/api/v2/habits").json()["questions"][0]["state"] == "yes"   # the same stored answer
    assert "control:mfa" in {t["key"] for t in plan(client)["done"]}
    assert client.put("/api/v2/actions/done", json={"key": "control:mfa", "done": False}).status == 200
    assert abs(expected(client) - before) <= 1
    assert "control:mfa" in {t["key"] for t in plan(client)["tasks"]}


def test_every_habit_can_be_marked_done(client):
    sign_up(client, "A", with_systems=False)
    for key in habits.KINDS:
        assert client.put("/api/v2/actions/done", json={"key": actions.habit_key(key), "done": True}).status == 200
    data = plan(client)
    assert data["tasks"] == [] and len(data["done"]) == len(habits.KINDS)
    assert client.get("/api/v2/habits").json()["score"] == 100


def test_marking_a_system_task_updates_the_plan(client):
    sign_up(client, "A")
    first = next(t for t in plan(client)["tasks"] if t["asset_id"] and not t.get("needs_version"))
    assert client.put("/api/v2/actions/done", json={"key": first["key"], "done": True}).status == 200
    data = plan(client)
    assert first["key"] in {t["key"] for t in data["done"]} and first["key"] not in {t["key"] for t in data["tasks"]}


def test_one_org_never_changes_another(empty_db, monkeypatch):
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    one, two = sign_up(Client(app), "A"), sign_up(Client(app), "B")
    before = {t["key"] for t in plan(two)["tasks"]}
    assert one.put("/api/v2/actions/done", json={"key": "habit:wifi", "done": True}).status == 200
    assert one.put("/api/v2/actions/done", json={"key": "control:patching", "done": True}).status == 200
    assert {t["key"] for t in plan(two)["tasks"]} == before
    assert plan(two)["done"] == []


def test_old_links_land_on_the_new_pages():
    js = (WEB / "static/js/app.js").read_text(encoding="utf-8")
    assert "const MOVED = { simulation: 'dashboard', habits: 'actions' };" in js
    assert "'simulation'" not in js.split("const MOVED")[0] and "'habits'" not in js.split("const MOVED")[0]


def test_how_we_calculate_is_linked_from_the_dashboard_figure():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    hero = html[html.index('id="dash-loss"'):html.index('id="dash-biggest"')]
    assert 'href="#howcalc"' in hero and 'id="page-howcalc"' in html
    assert '<script src="/static/js/howcalc.js" defer></script>' in html


def test_reports_and_summaries_do_not_point_at_removed_pages(client):
    sign_up(client, "A")
    for path in ("/report", "/summary", "/summary?for=insurer"):
        page = client.get(path).body.decode()
        for gone in ("#habits", "#simulation", "Security Habits", "Loss simulation"):
            assert gone not in page, (path, gone)


def test_no_orphan_references_to_removed_pages():
    pattern = re.compile(r"#habits|#simulation|page-habits|page-simulation|simulation\.js|hb-|sim-|/api/v2/simulation"
                         r"|loss_histogram|Security Habits|Loss simulation|data-page-link=\"(habits|simulation)\"")
    for path in [*WEB.rglob("*.js"), *WEB.rglob("*.html"), *WEB.rglob("*.css")]:
        assert not pattern.search(path.read_text(encoding="utf-8")), path
    for path in (ROOT / "tests").glob("test_*.py"):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"#sim-|#hb-|\"#habits\"|page-habits|page-simulation|simulation\.js", text), path.name


def test_every_protection_line_is_exactly_the_dashboard_change(client):
    """The engine keeps its random years when a protection changes, so a "yes" never raises the ₹ and every line
    is exactly the Dashboard's change; Undo restores the figure to the rupee."""
    sign_up(client, "A")
    for task in [t for t in plan(client)["tasks"] if t["key"].startswith("control:")]:
        before = expected(client)
        line = next(t for t in plan(client)["tasks"] if t["key"] == task["key"])["saved_inr"]
        assert client.put("/api/v2/actions/done", json={"key": task["key"], "done": True}).status == 200
        assert abs((before - expected(client)) - line) <= 1, task["key"]
        assert expected(client) <= before + 1
        assert client.put("/api/v2/actions/done", json={"key": task["key"], "done": False}).status == 200
        assert abs(expected(client) - before) <= 1


def test_engine_recalculates_once_when_its_random_years_changed(stored_db):
    from app.risk.settings import read_settings
    from app.services.assessment import ENGINE_SEEDS, recalculate_if_engine_changed
    assert recalculate_if_engine_changed() is True
    assert recalculate_if_engine_changed() is False
    with Session(stored_db) as db:
        assert read_settings(db, 0, "engine:")["seeds"] == ENGINE_SEEDS
