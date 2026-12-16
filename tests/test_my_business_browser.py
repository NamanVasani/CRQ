"""MB-2: My Business > "Add a system" with dropdowns only, in a real browser.

Software: a searchable list (type "Mi" -> only names starting with Mi; keyboard and mouse); Version: newest first with
"out of support" marks; then Add opens the optional "Tell us more" pop-up (Save or Skip) and puts it in the list. Temporary
database, free port, no internet.
"""
import json
from pathlib import Path

import pytest

from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect
CATALOG = Path(__file__).parents[1] / "app" / "web" / "static" / "catalog" / "software-catalog.json"


def watch_errors(pg):
    errors = []
    pg.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    pg.on("pageerror", lambda problem: errors.append(str(problem)))
    return errors


def open_business(pg, server):  # noqa: F811
    pg.goto(f"{server}/#business")
    expect(pg.locator("#page-business")).to_be_visible()
    expect(pg.locator("#mb-count")).to_contain_text("system")
    pg.click("#mb-picker-open")   # the "Pick from list" path, shown alone
    return pg.locator("#mb-manual")


def options(pg):
    return pg.locator("#mb-sw-list [role=option]")


def test_typing_mi_lists_only_names_starting_with_mi(server, page):  # noqa: F811
    errors = watch_errors(page)
    form = open_business(page, server)
    form.locator("#mb-sw-input").fill("M")
    many = options(page).count()
    form.locator("#mb-sw-input").fill("MI")
    texts = options(page).all_inner_texts()
    assert 3 < len(texts) - 1 < many - 1
    assert texts[-1] == "Other / not in list"
    for text in texts[:-1]:
        assert any(word.lower().startswith("mi") for word in text.replace("—", " ").split()), text
    assert "Microsoft — Windows" in texts and "Microsoft — Office" in texts
    form.locator("#mb-sw-input").fill("win")   # word prefix: Windows is found under Microsoft
    texts = options(page).all_inner_texts()
    assert texts[0].startswith("Microsoft — Windows")
    assert errors == [], errors


def test_windows_versions_are_newest_first_with_out_of_support_marks(server, page):  # noqa: F811
    errors = watch_errors(page)
    form = open_business(page, server)
    form.locator("#mb-sw-input").fill("Microsoft Win")
    options(page).filter(has_text="Microsoft — Windows").filter(has_not_text="Server").first.click()
    values = page.eval_on_selector_all("#mb-version option", "list => list.map(o => o.value)")
    assert values.index("11") < values.index("10") < values.index("8.1") < values.index("8") < values.index("7") < values.index("XP")
    assert values[-2:] == ["__unknown", "__other"]
    assert "out of support" in form.locator("#mb-version option[value='10']").inner_text()
    assert "out of support" not in form.locator("#mb-version option[value='11']").inner_text()
    form.locator("#mb-version").select_option("10")
    expect(page.locator("#mb-version-note")).to_be_visible()
    form.locator("#mb-version").select_option("11")
    expect(page.locator("#mb-version-note")).to_be_hidden()
    assert errors == [], errors


def test_the_screen_sorts_every_catalog_list_like_the_python_test(server, page):  # noqa: F811
    """The JSON is stored newest first (tests/test_catalog_versions.py); the screen's own sort keeps that order."""
    open_business(page, server)
    for item in json.loads(CATALOG.read_text())["products"]:
        shuffled = list(reversed(item["versions"]))
        assert page.evaluate("v => window.CRQ_versions.newestFirst(v)", shuffled) == item["versions"], item["product"]


def test_keyboard_picks_software_and_escape_closes(server, page):  # noqa: F811
    form = open_business(page, server)
    box = form.locator("#mb-sw-input")
    box.click()
    box.type("tally")
    expect(page.locator("#mb-sw-list")).to_be_visible()
    box.press("Escape")
    expect(page.locator("#mb-sw-list")).to_be_hidden()
    box.press("ArrowDown")
    expect(page.locator("#mb-sw-list")).to_be_visible()
    first = options(page).first.inner_text()
    box.press("ArrowDown")
    box.press("ArrowUp")
    box.press("Enter")
    expect(page.locator("#mb-sw-list")).to_be_hidden()
    assert box.input_value() == first and "Tally" in first
    assert page.locator("#mb-version").is_enabled()


def test_other_software_and_other_version_are_typed(server, page):  # noqa: F811
    errors = watch_errors(page)
    form = open_business(page, server)
    form.locator("#mb-sw-input").fill("zzqq")
    expect(page.locator("#mb-sw-list .combo-empty")).to_be_visible()
    options(page).filter(has_text="Other / not in list").click()
    expect(page.locator("#mb-sw-other")).to_be_visible()
    form.locator("[name=other_software]").fill("Our billing app")
    form.locator("#mb-version").select_option("__other")
    expect(page.locator("#mb-version-other")).to_be_visible()
    form.locator("[name=other_version]").fill("3.2")
    page.click("#mb-manual-save")
    page.click("#mb-more-skip")   # the optional pop-up: Skip = Medium
    expect(page.locator("#mb-manual-result")).to_contain_text("Added Our billing app")
    page.click("#mb-back")
    row = page.locator("#mb-rows tr.mb-row", has_text="Our billing app")
    expect(row.locator(".mb-version")).to_have_text("3.2")
    expect(row.locator(".mb-tier")).to_have_text("Medium")
    assert errors == [], errors


def test_full_add_appears_in_the_list(server, page):  # noqa: F811
    errors = watch_errors(page)
    form = open_business(page, server)
    before = len(page.evaluate("fetch('/api/inventory').then(r => r.json())")["assets"])
    form.locator("#mb-sw-input").fill("AnyD")
    options(page).first.click()
    form.locator("#mb-version").select_option("7")
    page.click("#mb-manual-save")
    page.select_option("#mb-importance", "critical")
    page.select_option("#mb-internet", "yes")
    page.select_option("#mb-kind", "Remote access")
    page.click("#mb-more-save")
    expect(page.locator("#mb-manual-result")).to_contain_text("Added AnyDesk")
    expect(form.locator("#mb-sw-input")).to_have_value("")
    expect(form.locator("#mb-version")).to_be_disabled()
    page.click("#mb-back")
    expect(page.locator("#mb-rows tr.mb-row")).to_have_count(before + 1)
    row = page.locator("#mb-rows tr.mb-row", has_text="AnyDesk").last
    expect(row.locator(".mb-version")).to_have_text("7")
    expect(row.locator(".mb-tier")).to_have_text("Critical")
    saved = next(a for a in page.evaluate("fetch('/api/inventory').then(r => r.json())")["assets"] if a["name"].startswith("AnyDesk"))
    assert saved["internet_facing"] is True and saved["asset_type"] == "Remote access"
    assert errors == [], errors


def test_phone_width_has_no_sideways_scroll_and_big_touch_rows(server, page):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": 390, "height": 844})
    form = open_business(page, server)
    form.locator("#mb-sw-input").fill("mi")
    expect(page.locator("#mb-sw-list")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "page scrolls sideways"
    assert options(page).first.bounding_box()["height"] >= 44
    options(page).first.click()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "page scrolls sideways"
    assert errors == [], errors
