"""The "Best-value habits" section on the Action Plan, right after Today, in a real browser."""
import pytest

from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)
from tests.test_mybusiness_paths_browser import api, watch_errors

expect = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed").expect


def test_section_after_today_without_duplicates(server, page):  # noqa: F811
    errors = watch_errors(page)
    page.goto(f"{server}/#actions")
    expect(page.locator("#ap-tasks h2").nth(1)).to_contain_text("Best-value habit")
    plan = api(page, "/api/v2/actions")
    keys = page.locator("#ap-tasks .task[data-key]").evaluate_all("nodes => nodes.map(n => n.dataset.key)")
    today, best = plan["today"], plan["best_habits"]
    assert keys[:today] == [t["key"] for t in plan["tasks"][:today]] and keys[today:today + len(best)] == best
    assert sorted(keys) == sorted({t["key"] for t in plan["tasks"]} | {d["key"] for d in plan["done"]})   # each task once
    for task in plan["tasks"]:
        if task["key"] in best:
            card = page.locator(f"#ap-tasks .task[data-key='{task['key']}']")
            if task["saved_inr"] > 0:
                expect(card.locator(".task-saving")).to_contain_text("lowers your yearly risk by about ₹")
            else:
                expect(card.locator(".task-saving")).not_to_contain_text("by about ₹")
                expect(card.locator("a[href='#settings-profile']")).to_be_visible()
    groups = page.locator("#ap-tasks .task-name", has_text="Good habits (")
    left = [t for t in plan["tasks"][today:] if not t.get("asset_id") and t["key"] not in best]
    expect(groups).to_have_text([f"Good habits ({len(left)})"])
    assert errors == [], errors
