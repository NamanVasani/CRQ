"""My Business: three separate paths, view-only lists, the optional "Tell us more" pop-up; the Dashboard uses real
data only and the same priority order. Real browser, temporary database, free port, no internet."""
import re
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
    expect(pg.locator("#mb-tabs .tab[aria-selected=true]")).to_have_count(1)


def opened(page):  # noqa: F811
    return page.locator("#mb-tabs .tab[aria-selected=true]").get_attribute("data-path")


@pytest.mark.parametrize("path", ["questions", "pick", "csv"])
def test_three_tabs_always_visible_exactly_one_open(server, page, path):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    page.click(OPENERS[path])
    expect(page.locator("#mb-tabs .tab")).to_have_text(["Answer simple questions", "Pick from list", "Upload CSV"])
    for name, section in SECTIONS.items():
        (expect(page.locator(section)).to_be_visible if name == path else expect(page.locator(section)).to_be_hidden)()
    assert opened(page) == path
    expect(page.locator("#mb-back")).to_have_count(0)
    expect(page.locator("#mb-choices")).to_have_count(0)
    assert errors == [], errors


def reopen(page, server):  # noqa: F811
    page.goto(f"{server}/#dashboard")
    expect(page.locator("#page-dashboard")).to_be_visible()
    open_business(page, server)


def test_default_tab_follows_the_last_way_systems_were_added(server, page, tmp_path):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    expect(page.locator("#mb-path-csv")).to_be_visible()   # the demo systems came from a CSV file
    assert opened(page) == "csv"
    pick_firefox(page)
    page.click("#mb-more-skip")
    expect(page.locator("#mb-pick-rows tr.mb-row")).to_have_count(1)
    assert opened(page) == "pick"                          # right after a manual add: stay on Pick from list
    reopen(page, server)
    expect(page.locator("#mb-path-pick")).to_be_visible()  # manual add after a CSV import → Pick from list
    assert opened(page) == "pick"
    copy = tmp_path / "owner_upload_50.csv"
    shutil.copy(FIXTURES / "owner_upload_50.csv", copy)
    page.click("#mb-csv-open")
    page.set_input_files("#biz-upload-file", str(copy))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-preview-save")).to_have_text("Save 50 systems", timeout=30000)
    page.click("#biz-preview-save")
    expect(page.locator("#mb-csv-count")).to_have_text("Systems from your CSV files (61)", timeout=60000)
    assert opened(page) == "csv"                           # right after an import: stay on Upload CSV
    reopen(page, server)
    expect(page.locator("#mb-path-csv")).to_be_visible()   # an import after manual adds → Upload CSV
    assert opened(page) == "csv"
    assert errors == [], errors


def test_questions_tab_has_no_list(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    page.click("#mb-questions-open")
    expect(page.locator("#mb-questions-list select").first).to_be_visible()
    expect(page.locator("#mb-path-questions table")).to_have_count(0)
    expect(page.locator("#page-business tr.mb-row:visible")).to_have_count(0)
    assert errors == [], errors


def test_no_edit_or_delete_buttons_anywhere(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_business(page, server)
    expect(page.locator("#mb-csv-rows tr.mb-row")).to_have_count(11)
    business = page.locator("#page-business")
    expect(business.get_by_role("button", name="Edit")).to_have_count(0)
    expect(business.get_by_role("button", name="Delete")).to_have_count(0)
    expect(business.locator("#mb-edit")).to_have_count(0)
    first = page.locator("#mb-csv-rows tr.mb-row").first
    expect(first.locator(".mb-tier")).not_to_be_empty()
    expect(first.locator(".mb-status")).not_to_be_empty()
    assert errors == [], errors


def ids_in(page, rows):  # noqa: F811
    return page.eval_on_selector_all(f"{rows} tr.mb-row", "rows => rows.map(r => r.dataset.assetId)")


def in_priority_order(page, source):  # noqa: F811
    return [a["id"] for a in api(page, "/api/inventory")["assets"] if a["source"] == source]


@pytest.mark.parametrize("width", [1440, 390])
def test_csv_box_then_every_csv_system_under_it_sorted(server, page, tmp_path, width):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": width, "height": 900})
    copy = tmp_path / "owner_upload_50.csv"
    shutil.copy(FIXTURES / "owner_upload_50.csv", copy)
    open_business(page, server)
    page.click("#mb-csv-open")
    expect(page.locator("#biz-upload")).to_be_visible()
    expect(page.locator("#mb-pick-list")).to_be_hidden()
    expect(page.locator("#mb-csv-list")).to_be_visible()
    expect(page.locator("#mb-csv-count")).to_have_text("Systems from your CSV files (11)")   # the demo CSV
    box = page.locator("#mb-csv-box").bounding_box()
    listing = page.locator("#mb-csv-list").bounding_box()
    assert listing["y"] > box["y"] + box["height"] - 1   # directly under the upload box
    page.set_input_files("#biz-upload-file", str(copy))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-preview-save")).to_have_text("Save 50 systems", timeout=30000)
    page.click("#biz-preview-save")
    expect(page.locator("#mb-csv-count")).to_have_text("Systems from your CSV files (61)", timeout=60000)
    expect(page.locator("#mb-csv-box")).to_be_visible()
    expect(page.locator("#mb-csv-rows tr.mb-row")).to_have_count(61)
    assert ids_in(page, "#mb-csv-rows") == in_priority_order(page, "imported")
    first = page.locator("#mb-csv-rows tr.mb-row").first
    expect(first.locator(".mb-tier")).not_to_be_empty()
    expect(first.locator(".mb-status")).not_to_be_empty()
    first.locator(".mb-check").click()
    expect(page.locator("#mb-csv-rows tr.row-details").first).to_be_visible()
    business = page.locator("#page-business")
    expect(business.get_by_role("button", name="Edit")).to_have_count(0)
    expect(business.get_by_role("button", name="Delete")).to_have_count(0)
    assert errors == [], errors


@pytest.mark.parametrize("width", [1440, 390])
def test_pick_box_then_every_picked_system_under_it_sorted(server, page, width):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": width, "height": 900})
    open_business(page, server)
    page.click("#mb-picker-open")
    expect(page.locator("#mb-csv-list")).to_be_hidden()
    expect(page.locator("#mb-pick-count")).to_have_text("Systems you added from the list (0)")
    expect(page.locator("#mb-pick-empty")).to_be_visible()
    pick_firefox(page)
    page.select_option("#mb-importance", "high")
    page.click("#mb-more-save")
    expect(page.locator("#mb-pick-count")).to_have_text("Systems you added from the list (1)")
    expect(page.locator("#mb-pick-empty")).to_be_hidden()
    expect(page.locator("#mb-pick-rows tr.mb-row")).to_have_text(re.compile("Mozilla Firefox"))
    pick_firefox(page)   # a second one, Medium: the High one stays first (the shared priority order)
    page.click("#mb-more-skip")
    expect(page.locator("#mb-pick-rows tr.mb-row")).to_have_count(2)
    assert ids_in(page, "#mb-pick-rows") == in_priority_order(page, "manual")
    page.reload()   # every system added this way, not only this visit's
    page.goto(f"{server}/#business")
    page.click("#mb-picker-open")
    expect(page.locator("#mb-pick-rows tr.mb-row")).to_have_count(2)
    box = page.locator("#mb-manual").bounding_box()
    assert page.locator("#mb-pick-list").bounding_box()["y"] > box["y"] + box["height"] - 1
    assert errors == [], errors


@pytest.mark.parametrize("width", [1440, 390])
def test_questions_show_only_the_questions(server, page, width):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": width, "height": 900})
    open_business(page, server)
    page.click("#mb-questions-open")
    expect(page.locator("#mb-questions-list select").first).to_be_visible()
    for hidden in ("#mb-pick-list", "#mb-csv-list", "#mb-path-pick", "#mb-path-csv"):
        expect(page.locator(hidden)).to_be_hidden()
    visible = page.eval_on_selector_all("#page-business .card", "cards => cards.filter(c => c.offsetParent).map(c => c.id)")
    assert visible == ["mb-path-questions"], visible
    assert errors == [], errors


def pick_firefox(page):  # noqa: F811
    if page.locator("#mb-picker-open").is_visible():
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
    expect(page.locator("#mb-csv-rows tr.mb-row")).to_have_count(11)
    mine = page.eval_on_selector_all("#mb-csv-rows tr.mb-row", "rows => rows.map(r => r.dataset.assetId)")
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
    expect(page.locator("#mb-path-questions")).to_be_visible()   # a new user: the questions tab
    assert opened(page) == "questions"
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
            assert page.locator(opener).bounding_box()["x"] + page.locator(opener).bounding_box()["width"] <= 390
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert errors == [], errors
