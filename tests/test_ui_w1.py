"""UI-W1: the approved wireframe as the customer UI, part 1: the look, the six-module menu, the Dashboard and
My Business (three tabs, add manually, edit, delete, status badges). Screenshots go to CRQ_EVIDENCE_SHOTS when set.
The browser fixtures (server, page) come from tests/test_browser.py."""
# ruff: noqa: F811
import os
import re

import pytest

from tests.test_browser import MODULES, open_module, page, playwright_api, server  # noqa: F401 (fixtures)

expect = playwright_api.expect
SIX = ["Dashboard", "My Business", "Action Plan", "Alerts", "Reports", "Settings"]   # merge-habits: the 6 menu items


def shot(page, name, full=True):
    folder = os.getenv("CRQ_EVIDENCE_SHOTS")
    if folder:
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(folder, f"UI-W1-{name}.png"), full_page=full)


def luminance(rgb):
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(page, selector):
    """Contrast ratio of the first element's text colour on its nearest non-transparent background."""
    fg, bg = page.evaluate("""selector => {
        const el = document.querySelector(selector);
        const rgb = text => text.match(/[\\d.]+/g).slice(0, 4).map(Number);
        let node = el, back = null;
        while (node) {
            const c = rgb(getComputedStyle(node).backgroundColor);
            if (c.length < 4 || c[3] > 0) { back = c.slice(0, 3); break; }
            node = node.parentElement;
        }
        return [rgb(getComputedStyle(el).color).slice(0, 3), back || [255, 255, 255]];
    }""", selector)
    light, dark = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.fixture
def csp_errors(page):
    errors = []
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    return errors




def test_ui_w1_phone_width_and_touch_targets(server, page):
    """WF-1: on a phone the menu sits on top (as in the wireframe); links and buttons are easy to tap."""
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(server)
    for module in ("dashboard", "business", "alerts"):
        open_module(page, module)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390, module
    open_module(page, "dashboard")
    expect(page.locator("#side")).not_to_have_class(re.compile(r"\bis-open\b"))   # folded again after picking a screen
    nav, main = page.locator("#side").bounding_box(), page.locator("#main").bounding_box()
    assert nav["y"] + nav["height"] <= main["y"] + 1   # the menu sits on top
    parts = page.evaluate("""() => [...document.querySelectorAll('#side, #side > *, #side-menu > *')].map(e =>
        `${e.id || e.className}:${Math.round(e.getBoundingClientRect().height)}:${getComputedStyle(e).display}`)
        .concat([`w=${innerWidth}`, `side=${document.querySelector('#side').className}`])""")
    assert nav["height"] <= 80 and main["y"] <= 80, parts   # deep test: folded behind ☰, content starts at the top
    expect(page.locator("#dash-full")).to_be_visible()
    assert page.locator("#menu-btn").bounding_box()["height"] >= 44
    page.click("#menu-btn")
    for selector in ("#side a[data-page-link=dashboard]", "#page-dashboard .head-actions .btn >> nth=0", "#dash-first"):
        assert page.locator(selector).bounding_box()["height"] >= 40, selector   # the wireframe's menu rows are 40px
    shot(page, "phone-dashboard", full=False)
    open_module(page, "alerts")
    for tab in page.get_by_role("tab").all():
        assert tab.bounding_box()["height"] >= 40
    shot(page, "phone-alerts", full=False)


def test_ui_w1_no_sideways_scroll_even_narrower_than_a_phone(server, page):
    """UI-W1 fix: at 330 px (narrower than the 390 px phone test, so wider Linux fonts on CI still fit) no module,
    pushes the page sideways: toolbars and buttons wrap."""
    page.set_viewport_size({"width": 330, "height": 800})
    page.goto(server)
    for module in MODULES:
        open_module(page, module)
        assert page.evaluate("document.documentElement.scrollWidth") <= 330, module
