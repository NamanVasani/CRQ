"""Front-end review (docs/FRONTEND_REVIEW.md): one clear next step per screen, in a real (hidden) browser.

The first-time path, links that open the right system, long lists that fold, progress counted the way the list is
shown, a message with "Try again" when CRQ cannot answer, tabs by keyboard, and the questions insurers ask.
Temporary database, free port, no internet.
"""
import re

import pytest

from app.wording import count_of, plain_day
from tests.test_browser import BROWSER_PASSWORD, page, server  # noqa: F401  (pytest fixtures)
from tests.test_wireframe_browser import api, no_sideways_scroll, open_page, watch_errors

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect


def test_count_of_uses_real_plurals():
    assert count_of(1, "problem") == "1 problem" and count_of(118, "problem") == "118 problems"
    assert count_of(0, "task") == "0 tasks" and plain_day("2026-12-31T10:00") == "31 Dec 2026" and count_of(2, "weakness", "weaknesses") == "2 weaknesses"


@pytest.mark.parametrize("width", [1280, 390])
def test_first_time_path_from_new_account_to_the_first_fix(server, page, width, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    errors = watch_errors(page)
    page.set_viewport_size({"width": width, "height": 844})
    page.context.clear_cookies()
    page.goto(server + "/login")
    page.click("#signup-open")
    expect(page.locator("#signup-hint")).to_be_visible()   # the password rule, before anything goes wrong
    page.fill("[name=email]", f"new{width}@example.in")
    page.fill("[name=password]", "a brand new password")
    page.fill("[name=business_name]", "Sharma Dental Clinic")
    page.click("#signup-button")
    page.wait_for_url(server + "/")
    empty = page.locator("#dash-empty")
    expect(empty).to_be_visible()
    assert empty.locator("a:visible, button:visible").count() == 1   # one thing to do
    for other in ("#dash-plan", "#dash-summary", "#dash-profile", "#dash-full"):
        expect(page.locator(other)).to_be_hidden()
    empty.locator("a, button").first.click()
    expect(page.locator("#page-business")).to_be_visible()
    expect(page.locator("#mb-next")).to_be_hidden()   # nothing added yet
    page.click("#mb-picker-open")
    page.fill("#mb-sw-input", "Firef")
    page.locator("#mb-sw-list [role=option]", has_text="Mozilla — Firefox").click()
    page.select_option("#mb-version", "128")
    page.click("#mb-manual-save")
    page.click("#mb-more-skip")
    expect(page.locator("#mb-next-text")).to_have_text("You have 1 system in CRQ. CRQ checks it every night.")
    no_sideways_scroll(page)
    page.locator("#mb-next a", has_text="See what to fix first").click()
    expect(page.locator("#page-actions")).to_be_visible()
    expect(page.locator("#ap-tasks .task").first).to_be_visible()
    assert errors == [], errors


def test_dashboard_fix_link_opens_that_system_and_back_returns(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_page(page, server, "dashboard")
    link = page.locator("#dash-systems a[href^='#actions?system=']").last
    system = link.get_attribute("href").split("=")[1]
    link.click()
    card = page.locator("#ap-tasks .task.is-target")
    expect(card).to_have_attribute("data-asset-id", system)
    expect(card).to_be_visible()
    page.go_back()
    expect(page.locator("#page-dashboard")).to_be_visible()
    expect(page).to_have_title("Dashboard · CRQ")
    assert errors == [], errors


def test_dashboard_opens_the_full_list_in_place(server, page):  # noqa: F811
    open_page(page, server, "dashboard")
    page.get_by_role("button", name="See all 11 systems").click()
    expect(page.locator("#dash-systems tr.dash-sys")).to_have_count(11)
    expect(page.locator("#page-dashboard")).to_be_visible()
    page.get_by_role("button", name="Show fewer").click()
    expect(page.locator("#dash-systems tr.dash-sys")).to_have_count(5)


def test_action_plan_counts_what_it_lists_and_folds_the_rest(server, page):  # noqa: F811
    open_page(page, server, "business")
    for number in range(14):   # more systems than the list shows at once
        made = page.evaluate("""n => fetch('/api/inventory/assets', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({name: `Shop PC ${n}`, asset_type: 'endpoint', criticality_tier: 'low', internet_facing: false,
                                  loss_low_inr: 1e4, loss_likely_inr: 4e4, loss_high_inr: 1e5,
                                  software: [{vendor: 'Mozilla', product: 'Firefox', version: '', version_unknown: true}]})}).then(async r => r.ok ? 'ok' : r.text())""", number)
        assert made == "ok", made
    page.goto("about:blank")
    open_page(page, server, "actions")
    expect(page.locator("#ap-after")).to_contain_text("when all done")
    plan = api(page, "/api/v2/actions")
    systems = {task["asset_id"] for task in plan["tasks"] if task.get("asset_id")}
    habits = [task for task in plan["tasks"] if not task.get("asset_id")]
    expect(page.locator("#ap-progress")).to_have_text(
        f"0 of {len(systems)} systems with something to fix are done · 0 of {len(habits)} good habits in place")
    more = page.locator("#ap-show-all")
    hidden = int(re.search(r"\d+", more.inner_text()).group())
    assert hidden >= 1
    shown = page.locator("#ap-tasks > .task:visible").count()
    more.click()
    expect(more).to_have_count(0)
    assert page.locator("#ap-tasks > .task:visible").count() == shown + hidden


def test_printing_the_plan_lists_every_task_and_the_screen_goes_back(server, page):  # noqa: F811
    open_page(page, server, "actions")
    expect(page.locator("#ap-tasks .task").first).to_be_visible()
    page.wait_for_load_state("networkidle")
    folded = page.locator("#ap-tasks .task[hidden], #ap-tasks .task-subs[hidden]")
    before = folded.count()
    assert before > 0
    page.emulate_media(media="print")
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    assert folded.count() == 0
    left = len(api(page, "/api/v2/actions")["tasks"])
    names = page.locator("#ap-tasks .task[data-key] .task-main > .task-name:visible")
    assert names.count() == left   # every task is on the paper
    assert page.locator("#ap-tasks .task-steps:visible").count() == 1   # steps: the first task, and any the owner opened
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    assert folded.count() == before


@pytest.mark.parametrize("name, url, box", [("dashboard", "**/api/v2/summary", "#dash-error"), ("actions", "**/api/v2/actions", "#ap-error"),
                                            ("alerts", "**/api/v2/alerts", "#al-list")])
def test_when_crq_cannot_answer_the_page_says_so_and_can_try_again(server, page, name, url, box):  # noqa: F811
    page.goto("about:blank")
    page.route(url, lambda route: route.abort())
    page.goto(f"{server}/#{name}")
    page.evaluate("sessionStorage.clear()")
    page.reload()
    problem = page.locator(f"{box} .load-error")
    expect(problem).to_contain_text("Could not reach CRQ")
    page.unroute(url)
    problem.get_by_role("button", name="Try again").click()
    expect(page.locator(".load-error:visible")).to_have_count(0)
    if name == "dashboard":
        expect(page.locator("#dash-loss")).to_contain_text("At least ₹")
        expect(page.locator("#dash-plan")).to_be_visible()


def test_tabs_work_with_the_arrow_keys(server, page):  # noqa: F811
    open_page(page, server, "business")
    expect(page.locator("#mb-csv-open")).to_have_attribute("aria-selected", "true")
    page.locator("#mb-csv-open").focus()
    page.keyboard.press("Home")
    expect(page.locator("#mb-questions-open")).to_be_focused()
    expect(page.locator("#mb-path-questions")).to_be_visible()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#mb-path-pick")).to_be_visible()
    assert page.locator("#mb-tabs [role=tab][tabindex='0']").count() == 1   # one stop for the Tab key


@pytest.mark.parametrize("width", [1280, 390])
def test_insurer_questions_open_from_the_report_and_are_saved(server, page, width):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(f"{server}/summary?for=insurer")
    no_sideways_scroll(page)
    page.locator("a[href='/#reports-insurer']").first.click()
    form = page.locator("#rp-insurer")
    expect(form.locator("select").first).to_be_visible()
    page.wait_for_load_state("networkidle")
    page.wait_for_function("""() => { const top = document.querySelector('#reports-insurer').getBoundingClientRect().top;
        return top >= 0 && top < 400; }""", timeout=5000)   # the card itself is in view, not hidden under the menu bar
    form.locator("[name=records_band]").select_option("1k_10k")
    form.locator("[name=remote_access]").select_option("yes")
    form.locator("[name=payment_checks]").select_option("no")
    expect(form.locator("[name=incidents_note]")).to_be_hidden()
    form.locator("[name=incidents]").select_option("yes")
    form.locator("[name=incidents_note]").fill("2024: one laptop")
    page.click("#rp-insurer-save")
    expect(page.locator("#rp-insurer-result")).to_contain_text("Saved")
    saved = api(page, "/api/v2/insurer")["answers"]
    assert (saved["remote_access"], saved["payment_checks"], saved["incidents"]) == (True, False, True)
    page.goto(f"{server}/summary?for=insurer")
    expect(page.locator("body")).to_contain_text("2024: one laptop")
    expect(page.locator("body")).to_contain_text("1,000 to 10,000")
    assert errors == [], errors


def test_how_we_calculate_shows_the_turnover_the_owner_gave(server, page):  # noqa: F811
    open_page(page, server, "howcalc")
    row = page.locator("#hc-rows tr", has_text="The most a bad year can cost")
    expect(row).to_contain_text("Turnover not given")
    ok = page.evaluate("""() => fetch('/api/v2/profile', {method: 'PUT', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({turnover_inr: '5,00,00,000'})}).then(r => r.ok)""")
    assert ok
    page.goto("about:blank")
    open_page(page, server, "howcalc")
    expect(row).to_contain_text("₹5 crore")


def test_login_error_is_cleared_when_switching_to_create_account(server, page, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    page.context.clear_cookies()
    page.goto(server + "/login")
    page.fill("[name=email]", "browser@example.in")
    page.fill("[name=password]", BROWSER_PASSWORD + "x")
    page.click("#login-button")
    expect(page.locator("#login-message")).to_have_text("Email or password is wrong.")
    expect(page.locator("#login-message")).to_have_class(re.compile("is-error"))
    page.click("#signup-open")
    expect(page.locator("#login-message")).to_be_empty()


def test_alerts_say_worldwide_and_open_the_system(server, stored_db, page):  # noqa: F811
    import json

    from sqlalchemy.orm import Session

    from app.clock import utcnow
    from app.db.models import Alert
    with Session(stored_db) as db:
        db.add(Alert(org_id=1, kind="kev", cve_id="CVE-2021-44228", title="t", created_at=utcnow(), detail=json.dumps(
            {"assets": [{"id": "EIS-WEB-01", "name": "Logistics Customer Portal", "software": ["Apache Log4j"], "label": "affected"}]})))
        db.commit()
    section = open_page(page, server, "alerts")
    expect(section).to_contain_text("worldwide")
    expect(section.locator(".tab", has_text="Act today")).to_have_text("Act today (1)")
    alert = section.locator(".alert-card", has_text="CVE-2021-44228")
    alert.get_by_role("link", name="Show me how").click()
    expect(page.locator("#page-actions")).to_be_visible()
    assert page.evaluate("location.hash") == "#actions?system=EIS-WEB-01"
