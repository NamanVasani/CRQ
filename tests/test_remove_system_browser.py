""""I don't use this" in a real browser: the pop-up names the system, Undo, a second tab, a viewer, the Dashboard's list and
the last system."""
import pytest
from sqlalchemy import update

from app.db.models import Membership
from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)
from tests.test_mybusiness_paths_browser import api, open_business, watch_errors

expect = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed").expect
OPEN = ".sys-remove-open"


def count(pg):
    return len(api(pg, "/api/inventory")["assets"])


def test_remove_and_undo_on_my_business(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    page.click("#mb-csv-open")
    row = page.locator("#mb-csv-rows tr.mb-row").first
    asset = row.get_attribute("data-asset-id")
    name = next(a["name"] for a in api(page, "/api/inventory")["assets"] if a["id"] == asset)
    row.locator(OPEN).click()
    expect(page.locator("#sys-remove-title")).to_have_text(f'Remove "{name}" from CRQ?')
    page.click("#sys-remove-no")                       # "Keep it" changes nothing
    expect(page.locator("#sys-remove")).to_be_hidden()
    assert count(page) == 11
    row.locator(OPEN).click()
    page.locator("#sys-remove-yes").dblclick()         # a double click removes one system, once
    expect(page.locator("#sys-undo-text")).to_contain_text(f"Removed {name}.")
    expect(page.locator("#mb-csv-count")).to_contain_text("(10)")
    expect(page.locator("#mb-path-csv")).to_be_visible()   # the open tab stays open
    expect(page.locator(f"#mb-csv-rows tr[data-asset-id='{asset}']")).to_have_count(0)
    page.click("#sys-undo-go")
    expect(page.locator("#sys-undo-text")).to_have_text(f"{name} is back in your list, as it was.")
    expect(page.locator("#mb-csv-count")).to_contain_text("(11)")
    expect(page.locator("#sys-undo-go")).to_be_hidden()
    assert errors == [], errors


def test_already_removed_in_another_tab(server, page):  # noqa: F811
    open_business(page, server)
    row = page.locator("#mb-csv-rows tr.mb-row").first
    other = page.context.browser.new_context(storage_state=page.context.storage_state()).new_page()
    open_business(other, server)
    asset = row.get_attribute("data-asset-id")
    row.locator(OPEN).click()
    other.locator(f"#mb-csv-rows tr[data-asset-id='{asset}'] {OPEN}").click()
    other.click("#sys-remove-yes")
    expect(other.locator("#sys-undo")).to_be_visible()
    page.click("#sys-remove-yes")
    expect(page.locator("#sys-undo-text")).to_contain_text("was already removed.")
    expect(page.locator("#sys-undo-go")).to_be_hidden()
    expect(page.locator("#mb-csv-count")).to_contain_text("(10)")


def test_dashboard_full_list_and_the_last_system(server, page, stored_db):  # noqa: F811
    errors = watch_errors(page)
    page.goto(f"{server}/#dashboard")
    expect(page.locator("#dash-systems tr.dash-sys")).to_have_count(5)
    expect(page.locator(f"#dash-systems {OPEN}")).to_have_count(0)   # the short list stays clean
    page.click("#dash-systems button")
    expect(page.locator(f"#dash-systems {OPEN}")).to_have_count(11)
    keep = page.locator("#dash-systems tr.dash-sys").first.get_attribute("data-asset-id")
    for asset in api(page, "/api/inventory")["assets"]:
        if asset["id"] != keep:
            page.evaluate("id => window.CRQ.call(`/api/inventory/assets/${id}`, { method: 'DELETE' })", asset["id"])
    page.reload()
    page.locator(f"#dash-systems {OPEN}").click()
    page.click("#sys-remove-yes")
    expect(page.locator("#dash-empty")).to_be_visible()
    expect(page.locator("#dash-full")).to_be_hidden()
    expect(page.locator("#sys-undo-go")).to_be_visible()             # the last one can be undone too
    page.click("#side a[data-page-link=actions]")
    expect(page.locator("#ap-empty")).to_be_visible()
    page.click("#sys-undo-go")
    expect(page.locator("#ap-empty")).to_be_hidden()
    assert count(page) == 1
    assert errors == [], errors


def test_a_viewer_has_no_button(server, page, stored_db):  # noqa: F811
    with stored_db.begin() as db:
        db.execute(update(Membership).values(role="viewer"))
    open_business(page, server)
    expect(page.locator("#mb-csv-rows tr.mb-row")).to_have_count(11)
    expect(page.locator(".mb-check")).to_have_count(11)
    expect(page.locator(OPEN)).to_have_count(0)
    page.click("#side a[data-page-link=dashboard]")
    page.click("#dash-systems button")
    expect(page.locator("#dash-systems tr.dash-sys")).to_have_count(11)
    expect(page.locator(OPEN)).to_have_count(0)
    assert page.evaluate("fetch('/api/inventory/assets/EIS-WEB-01', { method: 'DELETE', headers: { 'X-CSRF-Token': (document.cookie.match(/csrf[^=]*=([^;]+)/) || [])[1] || '' } }).then(r => r.status)") == 403
