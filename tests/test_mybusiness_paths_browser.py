"""My Business: three separate paths, view-only lists, the optional "Tell us more" pop-up; the Dashboard uses real
data only and the same priority order. Real browser, temporary database, free port, no internet."""
import shutil
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.auth import accounts, orgs
from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect
FIXTURES = Path(__file__).parent / "fixtures"
SECTIONS = {"questions": "#mb-path-questions", "pick": "#mb-path-pick", "csv": "#mb-path-csv"}
OPENERS = {"questions": "#mb-questions-open", "pick": "#mb-picker-open", "csv": "#mb-csv-open"}


def watch_errors(pg):
    errors = []
    pg.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    pg.on("pageerror", lambda problem: errors.append(str(problem)))
    return errors


def api(pg, url):
    return pg.evaluate("url => fetch(url).then(r => r.json())", url)


def open_business(pg, server):  # noqa: F811
    pg.goto(f"{server}/#business")
    expect(pg.locator("#page-business")).to_be_visible()
    expect(pg.locator("#mb-count")).to_contain_text("Your systems")


@pytest.mark.parametrize("path", ["questions", "pick", "csv"])
def test_each_path_shows_only_its_own_section(server, page, path):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    expect(page.locator("#mb-choices")).to_be_visible()
    expect(page.locator("#mb-all")).to_be_visible()
    for section in SECTIONS.values():
        expect(page.locator(section)).to_be_hidden()
    page.click(OPENERS[path])
    for name, section in SECTIONS.items():
        (expect(page.locator(section)).to_be_visible if name == path else expect(page.locator(section)).to_be_hidden)()
    expect(page.locator("#mb-choices")).to_be_hidden()
    expect(page.locator("#mb-all")).to_be_hidden()
    page.click("#mb-back")
    expect(page.locator("#mb-choices")).to_be_visible()
    expect(page.locator(SECTIONS[path])).to_be_hidden()
    assert errors == [], errors


def test_no_edit_or_delete_buttons_anywhere(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    expect(page.locator("#mb-rows tr.mb-row")).to_have_count(11)
    business = page.locator("#page-business")
    expect(business.get_by_role("button", name="Edit")).to_have_count(0)
    expect(business.get_by_role("button", name="Delete")).to_have_count(0)
    expect(business.locator("#mb-edit")).to_have_count(0)
    first = page.locator("#mb-rows tr.mb-row").first
    expect(first.locator(".mb-tier")).not_to_be_empty()
    expect(first.locator(".mb-status")).not_to_be_empty()
    assert errors == [], errors


def test_csv_shows_only_the_upload_box_then_only_that_files_systems(server, page, tmp_path):  # noqa: F811
    errors = watch_errors(page)
    copy = tmp_path / "owner_upload_50.csv"
    shutil.copy(FIXTURES / "owner_upload_50.csv", copy)
    open_business(page, server)
    page.click("#mb-csv-open")
    expect(page.locator("#biz-upload")).to_be_visible()
    expect(page.locator("#mb-all")).to_be_hidden()
    page.set_input_files("#biz-upload-file", str(copy))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-preview-save")).to_have_text("Save 50 systems", timeout=30000)
    page.click("#biz-preview-save")
    expect(page.locator("#mb-csv-done")).to_be_visible(timeout=60000)
    expect(page.locator("#mb-csv-box")).to_be_hidden()
    expect(page.locator("#mb-csv-rows tr")).to_have_count(50)
    expect(page.locator("#mb-csv-count")).to_have_text("50 systems from this file")
    expect(page.locator("#mb-csv-rows")).not_to_contain_text("Billing server")   # a demo system, not from this file
    assert page.locator("#mb-csv-rows tr").first.locator("td").count() == 3
    assert errors == [], errors


def pick_firefox(page):  # noqa: F811
    page.click("#mb-picker-open")
    form = page.locator("#mb-manual")
    form.locator("#mb-sw-input").fill("Firef")
    page.locator("#mb-sw-list [role=option]", has_text="Mozilla — Firefox").click()
    form.locator("#mb-version").select_option("128")
    page.click("#mb-manual-save")
    expect(page.locator("#mb-more")).to_be_visible()


def test_pick_add_then_skip_uses_the_defaults(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    pick_firefox(page)
    assert page.locator("#mb-more select").count() == 4
    assert page.locator("#mb-more .field-hint").count() == 4
    page.click("#mb-more-skip")
    expect(page.locator("#mb-more")).to_be_hidden()
    expect(page.locator("#mb-manual-result")).to_contain_text("Added Mozilla Firefox")
    saved = next(a for a in api(page, "/api/inventory")["assets"] if a["name"] == "Mozilla Firefox")
    assert saved["criticality_tier"] == "medium" and saved["asset_type"] == "Office PC / laptops"
    assert saved["software"][0]["version"] == "128"
    assert errors == [], errors


def test_pick_add_then_save_uses_the_answers(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    pick_firefox(page)
    page.select_option("#mb-importance", "high")
    page.select_option("#mb-internet", "no")
    page.select_option("#mb-cost", index=2)
    page.click("#mb-more-save")
    expect(page.locator("#mb-manual-result")).to_contain_text("Added Mozilla Firefox")
    saved = next(a for a in api(page, "/api/inventory")["assets"] if a["name"] == "Mozilla Firefox")
    size = api(page, "/api/v2/business/questions")["sizes"][1]
    assert saved["criticality_tier"] == "high" and saved["internet_facing"] is False
    assert saved["loss_likely_inr"] == size["likely_inr"]
    assert errors == [], errors


def test_dashboard_total_is_the_sum_of_the_systems_and_order_matches(server, page):  # noqa: F811
    errors = watch_errors(page)
    data = api(page, "/api/v2/summary")
    assert data["parts"]["other_risks"] == 0
    assert data["expected_loss"] == pytest.approx(sum(s["expected_loss"] for s in data["systems"]), abs=1)
    page.goto(server)
    expect(page.locator("#dash-full")).to_be_visible()
    expect(page.locator("#dash-scenarios")).to_be_hidden()
    expect(page.locator("#dash-systems tr.dash-sys")).to_have_count(5)
    dash = page.eval_on_selector_all("#dash-systems tr.dash-sys", "rows => rows.map(r => r.dataset.assetId)")
    open_business(page, server)
    expect(page.locator("#mb-rows tr.mb-row")).to_have_count(11)
    mine = page.eval_on_selector_all("#mb-rows tr.mb-row", "rows => rows.map(r => r.dataset.assetId)")
    assert dash == mine[:5]
    assert [a["id"] for a in api(page, "/api/inventory")["assets"]] == [s["id"] for s in data["systems"]]
    assert errors == [], errors


def test_empty_account_has_one_button_to_my_business(server, page, stored_db):  # noqa: F811
    errors = watch_errors(page)
    with Session(stored_db) as db:
        user, _ = accounts.create_user(db, "empty@example.in", "empty account password")
        orgs.place_new_user(db, user)
    page.context.clear_cookies()
    page.goto(server + "/login")
    page.fill("[name=email]", "empty@example.in")
    page.fill("[name=password]", "empty account password")
    page.click("#login-button")
    page.wait_for_url(server + "/")
    expect(page.locator("#dash-empty")).to_be_visible()
    expect(page.locator("#dash-full")).to_be_hidden()
    expect(page.locator("#dash-profile")).to_be_hidden()
    expect(page.locator("#dash-summary")).to_be_hidden()
    assert page.locator("#dash-empty a, #dash-empty button").count() == 1
    page.click("#dash-empty-go")
    expect(page.locator("#page-business")).to_be_visible()
    expect(page.locator("#mb-empty")).to_be_visible()
    assert errors == [], errors


@pytest.mark.parametrize("where", ["", "#business"])
def test_phone_width_has_no_sideways_scroll(server, page, where):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(server + "/" + where)
    page.wait_for_timeout(800)
    for opener in ([""] if not where else ["", *OPENERS.values()]):
        if opener:
            page.click(opener)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        if opener:
            page.click("#mb-back")
    assert errors == [], errors
