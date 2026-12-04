"""UI-W1: the approved wireframe as the customer UI, part 1: the look, the six-module menu, the Dashboard and
My Business (three tabs, add manually, edit, delete, status badges). Screenshots go to CRQ_EVIDENCE_SHOTS when set.
The browser fixtures (server, page) come from tests/test_browser.py."""
# ruff: noqa: F811
import os
import re

import pytest

from tests.test_browser import MODULES, open_module, page, playwright_api, server  # noqa: F401 (fixtures)

expect = playwright_api.expect
SIX = ["Dashboard", "My Business", "Action Plan", "Security Habits", "Alerts & Reports", "Settings"]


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


def test_ui_w1_six_modules_in_order_with_the_wireframe_look(server, page, csp_errors):
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    links = page.locator("#modules-nav > ul > li:not(.advanced-only) a")
    assert [text.strip() for text in links.all_inner_texts()] == SIX
    nav = page.locator("#modules-nav")
    assert nav.evaluate("n => getComputedStyle(n).backgroundColor") == "rgb(15, 27, 45)"            # #0F1B2D
    active = page.locator("#modules-nav a[aria-current=page]")
    expect(active).to_have_text("Dashboard")
    assert active.evaluate("n => getComputedStyle(n).backgroundColor") == "rgb(30, 52, 80)"        # #1E3450
    assert page.locator(".side-dot").evaluate("n => getComputedStyle(n).color") == "rgb(60, 199, 174)"   # #3CC7AE
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(244, 246, 249)"     # #F4F6F9
    assert page.locator("#dash-add").evaluate("n => getComputedStyle(n).backgroundColor") == "rgb(14, 124, 107)"  # #0E7C6B
    assert "Inter" in page.evaluate("getComputedStyle(document.body).fontFamily")
    expect(page.locator("#dash-systems .amount").first).to_be_visible()
    for selector in ("#modules-nav a:not([aria-current])", "#modules-nav a[aria-current=page]", "#dash-greeting", ".kpi-label",
                     "#dash-level", "#dash-add", "#dash-share", "#dash-systems .amount", "#dash-cap", ".dash-card p"):
        assert contrast(page, selector) >= 4.5, selector
    page.goto(server + "/#reports")   # the old Reports address opens Alerts & Reports
    expect(page.locator("#mod-alerts")).to_be_visible()
    expect(page.locator("#mod-alerts-title")).to_have_text("Alerts & Reports")
    assert not [e for e in csp_errors if "Content Security Policy" in e], csp_errors


def test_ui_w1_dashboard(server, page, csp_errors):
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    expect(page.locator("#dash-greeting")).to_contain_text("Evergreen Infotech Solutions")
    expect(page.locator("#dash-level")).to_have_text(re.compile("^(Low|Medium|High)$"))
    expect(page.locator("#dash-likely")).to_contain_text("₹")
    expect(page.locator("#dash-badyear")).to_contain_text("A bad year (1 in 20)")
    expect(page.locator("#dash-habits")).to_have_text("0")
    expect(page.locator("#dash-biggest-name")).not_to_be_empty()
    expect(page.locator("#dash-quick")).to_contain_text("₹")
    assert page.locator("#dash-recent li").count() >= 1
    bars = page.locator("#dash-systems li")
    expect(bars.first).to_contain_text("/yr")
    assert bars.count() >= 3
    expect(page.locator("#dash-systems li", has_text="not tied to one system").first).to_be_visible()   # FIX-M2: named other risks
    expect(page.locator("#dash-cap")).to_contain_text("does not know your turnover")   # RISK-T3 nudge (no band)
    shot(page, "dashboard")
    page.locator("#dash-add").click()
    expect(page.locator("#mod-business")).to_be_visible()
    assert not [e for e in csp_errors if "Content Security Policy" in e], csp_errors


def test_ui_w1_my_business_tabs_add_edit_delete(server, page, csp_errors):
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    open_module(page, "business")
    tabs = page.get_by_role("tab")
    expect(tabs).to_have_text(["Answer simple questions", "Add manually", "Upload a list"])
    expect(page.locator("#biz-wizard-card")).to_be_visible()
    expect(page.locator("#biz-manual-card")).to_be_hidden()
    page.locator("#biz-tab-quick").focus()
    page.keyboard.press("ArrowRight")   # arrow keys move between tabs
    expect(page.locator("#biz-tab-manual")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#biz-manual-card")).to_be_visible()
    shot(page, "business-manual")
    form = page.locator("#biz-manual")
    form.get_by_role("button", name="Save", exact=True).click()   # no name: refused in plain words
    expect(page.locator("#biz-manual-result")).to_contain_text("Give the system a name")
    form.get_by_label("System name").fill("Office website")
    form.get_by_label("What kind of system?").select_option("Website / web app")
    form.get_by_label("Software", exact=True).fill("WordPress")
    form.get_by_label(re.compile("^Large")).check()
    form.get_by_label("Reachable from the internet").check()
    form.get_by_role("button", name="Save & add another").click()
    expect(page.locator("#biz-manual-result")).to_contain_text("Added Office website ✓")
    expect(form.get_by_label("System name")).to_have_value("")   # ready for the next one
    expect(page.locator("#biz-manual-card")).to_be_visible()
    row = page.locator("#biz-rows tr", has_text="Office website")
    expect(row).to_contain_text("WordPress")
    expect(row).to_contain_text("not given")
    expect(row.locator(".status")).to_have_text("Version needed to check")   # R1-A
    expect(row).to_contain_text("Large")
    expect(page.locator("#biz-count")).to_have_text("(12)")
    # Edit: the form fills in, the change is saved, the row shows it
    row.get_by_role("button", name="Edit Office website").click()
    expect(page.locator("#biz-manual-title")).to_have_text("Edit Office website")
    expect(form.get_by_label("Software", exact=True)).to_have_value("WordPress")
    expect(form.get_by_label(re.compile("^Large"))).to_be_checked()
    form.get_by_label("Version").fill("6.4.2")
    form.get_by_label(re.compile("^Small")).check()
    form.get_by_role("button", name="Save changes").click()
    expect(page.locator("#biz-manual-result")).to_contain_text("Saved changes to Office website")
    row = page.locator("#biz-rows tr", has_text="Office website")
    expect(row).to_contain_text("6.4.2")
    expect(row).to_contain_text("Small")
    expect(row.locator(".status")).not_to_have_text("Version needed to check")
    expect(row.locator(".status")).not_to_have_text(re.compile("Checked|Up to date"))   # no NVD data in tests: never "checked"
    # Own amount
    row.get_by_role("button", name="Edit Office website").click()
    form.get_by_label("Your own amount in ₹").fill("3,00,000")
    form.get_by_role("button", name="Save changes").click()
    expect(page.locator("#biz-rows tr", has_text="Office website")).to_contain_text("about ₹3 lakh")
    # A system with weaknesses shows the count
    expect(page.locator("#biz-rows tr", has_text="Partner File Exchange").locator(".status")).to_have_text(re.compile(r"^\d+ problems? found"))
    page.locator("#biz-list-card .biz-more summary").click()   # FIX-M1: the download sits in a small menu
    expect(page.locator("#biz-list-card a[href='/api/export/inventory.csv']")).to_have_text("Download list")
    shot(page, "business-list")
    page.locator("#biz-rows tr", has_text="Office website").get_by_role("button", name="Delete Office website").click()
    expect(page.locator("#biz-list-message")).to_contain_text("Office website deleted")
    expect(page.locator("#biz-rows")).not_to_contain_text("Office website")
    page.locator("#biz-tab-csv").click()
    expect(page.locator("#biz-drop")).to_contain_text("Drag your file here")
    expect(page.locator("#biz-upload-card a[href='/api/inventory/template.csv']")).to_be_visible()
    page.locator("#biz-upload button[type=submit]").click()
    expect(page.locator("#biz-upload-result")).to_contain_text("Choose a CSV file first")
    shot(page, "business-upload")
    assert not [e for e in csp_errors if "Content Security Policy" in e], csp_errors


def test_ui_w1_phone_width_and_touch_targets(server, page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(server)
    for module in ("home", "business", "alerts"):
        open_module(page, module)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390, module
    open_module(page, "home")
    nav, main = page.locator("#modules-nav").bounding_box(), page.locator("#main").bounding_box()
    assert nav["y"] + nav["height"] <= main["y"] + 1   # the menu sits on top
    for selector in ("#modules-nav a[data-module-link=home]", "#dash-add", "#dash-biggest-card .small-link"):
        assert page.locator(selector).bounding_box()["height"] >= 44, selector
    shot(page, "phone-dashboard", full=False)
    open_module(page, "business")
    for tab in page.get_by_role("tab").all():
        assert tab.bounding_box()["height"] >= 44
    shot(page, "phone-business", full=False)


def test_ui_w1_no_sideways_scroll_even_narrower_than_a_phone(server, page):
    """UI-W1 fix: at 330 px (narrower than the 390 px phone test, so wider Linux fonts on CI still fit) no module,
    expert ones included, pushes the page sideways: toolbars and buttons wrap."""
    page.set_viewport_size({"width": 330, "height": 800})
    page.goto(server)
    for module in MODULES:
        open_module(page, module)
        assert page.evaluate("document.documentElement.scrollWidth") <= 330, module
