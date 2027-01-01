"""Excel upload in a real browser: choose the .xlsx, see the warnings and the hidden row that is not ticked, save."""
import pytest

from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)
from tests.test_excel_upload import HEAD, book
from tests.test_mybusiness_paths_browser import open_business, watch_errors

expect = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed").expect


def test_upload_an_excel_file(server, page, tmp_path):  # noqa: F811
    errors = watch_errors(page)
    made = book([["Our computers"], HEAD, ["Shop", "high", "yes", "WordPress", "6.4.2"], ["DB box", "high", "no", "MariaDB", 10.1],
                 ["Old till", "low", "no", "TallyPrime", "4.1"]])
    made.active.row_dimensions[5].hidden = True
    made.save(tmp_path / "list.xlsx")
    open_business(page, server)
    page.click("#mb-csv-open")
    page.set_input_files("#biz-upload-file", str(tmp_path / "list.xlsx"))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-preview-save")).to_have_text("Save 2 systems", timeout=30000)
    rows = page.locator("#biz-preview-rows tr")
    expect(rows.nth(1).locator(".preview-warning")).to_contain_text("number 10.1, but it may have been 10.10")
    expect(page.locator("#biz-preview-summary")).to_contain_text("1 version was left empty, because Excel may have changed it")
    expect(rows.nth(1).locator(".preview-programs")).to_contain_text("version not known")
    expect(rows.nth(2).locator(".preview-keep")).not_to_be_checked()
    rows.nth(2).locator(".preview-keep").check()
    expect(page.locator("#biz-preview-save")).to_have_text("Save 3 systems")
    rows.nth(2).locator(".preview-keep").uncheck()
    page.click("#biz-preview-save")
    expect(page.locator("#mb-csv-count")).to_have_text("Systems from your files (13)", timeout=60000)
    with page.expect_download() as got:
        page.click("#mb-csv-sample")
    assert got.value.suggested_filename == "crq-inventory-template.xlsx"
    assert errors == [], errors
