"""BLANK-5: five customer screens are emptied for a redesign; only the Dashboard keeps its content.

Each emptied screen shows only its title. Every one of the six screens opens with zero console errors
(this includes CSP violations, which Chromium reports as console errors), on a computer and on a phone.
"""
import pytest

from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")

EMPTIED = {"business": "My Business", "actions": "Action Plan", "habits": "Security Habits",
           "alerts": "Alerts & Reports", "settings": "Settings"}
MENU = ["Dashboard", "My Business", "Action Plan", "Security Habits", "Alerts & Reports", "Settings"]


@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_blank5_six_screens_open_without_errors(server, page, width, height):  # noqa: F811
    errors = []
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda problem: errors.append(str(problem)))
    page.set_viewport_size({"width": width, "height": height})
    expect = playwright_api.expect
    page.goto(server + "/#home")
    expect(page.locator("#mod-home-title")).to_be_visible()
    expect(page.locator("#company")).to_be_attached()
    expect(page.locator("#logout")).to_be_attached()
    expect(page.locator("#dash-add")).to_be_attached()
    expect(page.locator("#getting-started")).to_be_attached()
    names = [text.strip() for text in page.locator("#modules-nav [data-module-link]").all_text_contents()][:6]
    assert all(got.startswith(want) for got, want in zip(names, MENU, strict=True))   # badge may add a count
    for name, title in EMPTIED.items():
        page.goto(server + f"/#{name}")
        module = page.locator(f"#mod-{name}")
        expect(module).to_be_visible()
        expect(page.locator(f"#mod-{name}-title")).to_have_text(title)
        assert module.evaluate("m => m.children.length") == 1   # only the title, nothing else
        assert module.inner_text().strip() == title
        expect(page.locator("#mod-home")).to_be_hidden()
    page.goto(server + "/#home")
    page.click("#dash-add")   # a Dashboard link into an emptied screen still opens it
    expect(page.locator("#mod-business")).to_be_visible()
    page.wait_for_timeout(800)
    assert errors == [], errors


def test_blank5_expert_modules_hidden_by_default(server, page):  # noqa: F811
    page.goto(server + "/#assets")
    playwright_api.expect(page.locator("#mod-assets")).to_be_hidden()
    playwright_api.expect(page.locator("#modules-nav a[data-module-link=assets]")).to_be_hidden()
