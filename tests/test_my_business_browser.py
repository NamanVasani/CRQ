"""MB-1: the My Business screen in a real browser.

The list (name + version, importance, threat status, Details, Edit, Delete), "Add manually" with the
Company -> Software -> Version dropdowns, "Import CSV" with live steps up to Done, the empty state, and a phone
width with nothing cut off. Every screen opens with zero console errors (this includes CSP violations).
Set CRQ_MB_SHOTS to a folder to save screenshots.
"""
import os
import shutil
from pathlib import Path

import pytest

from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect
FIXTURES = Path(__file__).parent / "fixtures"


def shot(pg, name):
    folder = os.getenv("CRQ_MB_SHOTS")
    if folder:
        pg.screenshot(path=os.path.join(folder, f"{name}.png"), full_page=True)


def watch_errors(pg):
    errors = []
    pg.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    pg.on("pageerror", lambda problem: errors.append(str(problem)))
    return errors


def open_business(page, server):  # noqa: F811
    page.goto(server + "/#business")
    expect(page.locator("#mod-business")).to_be_visible()
    expect(page.locator("#mb-count")).to_have_text("11 systems")


def no_sideways_scroll(pg):
    assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "page scrolls sideways"


def test_list_add_edit_delete(server, page):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": 1280, "height": 900})
    open_business(page, server)
    rows = page.locator("#mb-rows > li")
    expect(rows).to_have_count(11)
    for index in range(11):   # every row: name, version, importance, a short threat status, Edit and Delete
        row = rows.nth(index)
        expect(row.locator(".mb-name strong")).not_to_be_empty()
        assert row.locator(".mb-tier").inner_text() in {"Critical", "High", "Medium", "Low"}
        assert row.locator(".status").inner_text() in {"Actively attacked", "Update available", "Out of support", "OK",
                                                         "Version needed", "Can't check", "Checking…", "Not checked yet", "Add software"}
        expect(row.get_by_role("button", name="Edit")).to_be_visible()
        expect(row.get_by_role("button", name="Delete")).to_be_visible()
    rows.first.locator("summary").click()
    expect(rows.first.locator(".mb-details ul li").first).to_be_visible()
    expect(page.locator("#mod-business")).not_to_contain_text("Download")
    shot(page, "mb-desktop")

    # add manually through the dropdown chain
    form = page.locator("#mb-manual")
    form.locator("[name=vendor]").fill("Mozilla")
    assert page.locator("#mb-product-list option[value='Firefox']").count() == 1
    form.locator("[name=product]").fill("Firefox")
    form.locator("[name=product]").dispatch_event("change")
    assert page.locator("#mb-version-list option[value='128']").count() == 1
    form.locator("[name=version]").fill("128")
    form.locator("#mb-manual-importance label", has_text="High").click()
    page.click("#mb-manual-save")
    expect(page.locator("#mb-manual-result")).to_contain_text("Added Mozilla Firefox")
    expect(page.locator("#mb-count")).to_have_text("12 systems")
    added = page.locator("#mb-rows > li", has_text="Mozilla Firefox")
    expect(added.locator(".mb-version")).to_have_text("128")
    expect(added.locator(".mb-tier")).to_have_text("High")

    # "Other / not in list": typed by hand
    form.locator("[name=product]").fill("Other / not in list")
    form.locator("[name=product]").dispatch_event("input")
    expect(form.locator("[name=product]")).to_have_value("")
    form.locator("[name=product]").fill("Our billing app")
    form.locator("#mb-manual-importance label", has_text="Low").click()
    page.click("#mb-manual-save")
    expect(page.locator("#mb-count")).to_have_text("13 systems")
    expect(page.locator("#mb-rows > li", has_text="Our billing app").locator(".mb-tier")).to_have_text("Low")

    # edit: version and importance in a small dialog
    added.get_by_role("button", name="Edit").click()
    dialog = page.locator("#mb-edit")
    expect(dialog).to_be_visible()
    expect(dialog.locator("[name=version]")).to_have_value("128")
    dialog.locator("[name=version]").fill("115")
    dialog.locator("#mb-edit-importance label", has_text="Low").click()
    page.click("#mb-edit-save")
    expect(dialog).to_be_hidden()
    expect(added.locator(".mb-version")).to_have_text("115")
    expect(added.locator(".mb-tier")).to_have_text("Low")

    # delete with a confirm (the page fixture accepts it); the Dashboard numbers follow
    added.get_by_role("button", name="Delete").click()
    expect(page.locator("#mb-count")).to_have_text("12 systems")
    expect(page.locator("#mb-rows > li", has_text="Mozilla Firefox")).to_have_count(0)
    assert page.evaluate("fetch('/api/inventory').then(r => r.json()).then(d => d.assets.length)") == 12
    page.wait_for_timeout(300)
    assert errors == [], errors


@pytest.mark.parametrize("name,rows", [("naman_upload.csv", 5), ("owner_upload_50.csv", 50)])
def test_csv_import_shows_every_step_to_done(server, page, tmp_path, name, rows):  # noqa: F811
    errors = watch_errors(page)
    copy = tmp_path / name
    shutil.copy(FIXTURES / name, copy)
    open_business(page, server)
    page.click("#mb-tab-csv")
    expect(page.locator("#mb-manual")).to_be_hidden()
    page.set_input_files("#biz-upload-file", str(copy))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-upload-preview")).to_be_visible(timeout=30000)
    summary = page.locator("#biz-preview-summary")
    expect(summary).to_contain_text(f"{rows} rows read")
    expect(summary).to_contain_text("0 need a fix")
    page.click("#biz-preview-save")
    result = page.locator("#biz-upload-result")
    expect(result).to_contain_text("Done:", timeout=60000)
    labels = page.locator("#biz-upload-steps li").all_inner_texts()
    for step in ("Uploading file", "Reading", "Checking rows", "Saving", "Done"):
        assert any(step in label for label in labels), (step, labels)
    assert page.locator("#biz-upload-steps li.is-done").count() == len(labels)
    expect(result).not_to_contain_text("not saved")
    saved = page.evaluate("fetch('/api/inventory').then(r => r.json()).then(d => d.assets.length)")
    assert saved == 11 + rows
    expect(page.locator("#mb-count")).to_have_text(f"{11 + rows} systems")
    if rows == 50:
        shot(page, "mb-csv-done")
    assert errors == [], errors


def test_empty_state_and_phone_width(server, page):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": 390, "height": 844})
    open_business(page, server)
    no_sideways_scroll(page)
    page.locator("#mb-rows > li").first.locator("summary").click()
    no_sideways_scroll(page)
    shot(page, "mb-phone")
    page.click("#mb-tab-csv")
    no_sideways_scroll(page)
    ids = page.evaluate("fetch('/api/inventory').then(r => r.json()).then(d => d.assets.map(a => a.id))")
    for asset_id in ids:
        assert page.evaluate("id => fetch('/api/inventory/assets/' + encodeURIComponent(id), {method: 'DELETE'}).then(r => r.ok)", asset_id)
    page.reload()
    expect(page.locator("#mb-count")).to_have_text("0 systems")
    expect(page.locator("#mb-empty")).to_be_visible()
    expect(page.locator("#mb-rows")).to_be_hidden()
    expect(page.locator("#mb-tab-manual")).to_be_visible()
    expect(page.locator("#mb-tab-csv")).to_be_visible()
    no_sideways_scroll(page)
    shot(page, "mb-empty-phone")
    assert errors == [], errors
