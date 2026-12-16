"""WF-1: the whole web app, styled like the owner's wireframe, in a real (hidden) browser.

Every screen (the 8 menu items, How we calculate and the login page) opens with zero console errors (this includes
CSP violations) and no sideways scroll at desktop and at a 390px phone width. Then the key actions of each screen:
add / edit / delete a system with the dropdowns, the Threat check details, the CSV import of the owner's 50-row
file with live steps, "What if I fix…", Mark done, a habit, Dismiss an alert, the reports and "Sent before",
the business profile, password change and invites. Temporary database, free port, no internet.
Set CRQ_WF_SHOTS to a folder to save screenshots.
"""
import json
import os
import shutil
from pathlib import Path

import pytest

from tests.test_browser import BROWSER_PASSWORD, page, server  # noqa: F401  (pytest fixtures)

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect
FIXTURES = Path(__file__).parent / "fixtures"
PAGES = {"dashboard": "Good", "business": "My Business", "simulation": "Loss simulation", "actions": "Action Plan",
         "habits": "Security Habits", "alerts": "Alerts", "reports": "Reports", "settings": "Settings",
         "howcalc": "How we calculate"}
MENU = ["Dashboard", "My Business", "Loss simulation", "Action Plan", "Security Habits", "Alerts", "Reports", "Settings"]


def shot(pg, name):
    folder = os.getenv("CRQ_WF_SHOTS")
    if folder:
        pg.screenshot(path=os.path.join(folder, f"{name}.png"), full_page=True)


def watch_errors(pg):
    errors = []
    pg.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    pg.on("pageerror", lambda problem: errors.append(str(problem)))
    return errors


def no_sideways_scroll(pg):
    assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "page scrolls sideways"


def open_page(pg, server, name):  # noqa: F811
    pg.goto(f"{server}/#{name}")
    section = pg.locator(f"#page-{name}")
    expect(section).to_be_visible()
    expect(section.locator("h1")).to_contain_text(PAGES[name])
    return section


def api(pg, url):
    return pg.evaluate("url => fetch(url).then(r => r.json())", url)


@pytest.mark.parametrize("width", [1280, 390])
def test_every_screen_opens_clean_at_desktop_and_phone_width(server, page, width):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(server + "/")
    assert page.locator("#side .nav-link").all_inner_texts() == MENU   # 8 menu items, in this order
    for name in PAGES:
        open_page(page, server, name)
        page.wait_for_load_state("networkidle")
        assert page.locator("[data-page]:visible").count() == 1
        no_sideways_scroll(page)
        shot(page, f"{name}-{width}")
    assert errors == [], errors


@pytest.mark.parametrize("width", [1280, 390])
def test_login_page_is_welcome_back(server, page, width):  # noqa: F811
    errors = watch_errors(page)
    page.set_viewport_size({"width": width, "height": 900})
    page.context.clear_cookies()   # logged out
    page.goto(server + "/login")
    expect(page.locator("h1")).to_have_text("Welcome back")
    expect(page.locator("#login-button")).to_have_text("Sign in")
    expect(page.locator(".login-quote")).to_contain_text("You could lose about")
    no_sideways_scroll(page)
    page.fill("[name=email]", "browser@example.in")
    page.fill("[name=password]", "wrong password!!")
    page.click("#login-button")
    expect(page.locator("#login-message")).not_to_be_empty()
    page.fill("[name=password]", BROWSER_PASSWORD)
    page.click("#login-button")
    page.wait_for_url(server + "/")
    expect(page.locator("#page-dashboard")).to_be_visible()
    assert [e for e in errors if "Failed to load resource" not in e] == [], errors   # the wrong password answers 401


def test_dashboard_shows_real_figures_systems_and_top_fixes(server, page):  # noqa: F811
    errors = watch_errors(page)
    section = open_page(page, server, "dashboard")
    summary = api(page, "/api/v2/summary")
    expect(page.locator("#dash-title")).to_contain_text(summary["company"])
    expect(page.locator("#dash-full")).to_be_visible()
    expect(page.locator("#dash-loss")).to_contain_text("≈ ₹")
    expect(page.locator("#dash-level")).to_have_text(f"{summary['level']} risk")
    expect(page.locator("#dash-range")).to_contain_text("A bad year (1 in 20)")
    expect(page.locator("#dash-scenarios .card")).to_have_count(4)
    expect(page.locator("#dash-systems tr")).to_have_count(6)   # 5 systems + "See all 11 systems"
    expect(page.locator("#dash-systems")).to_contain_text("See all 11 systems")
    expect(page.locator("#dash-fixes .fix")).to_have_count(3)
    expect(page.locator("#dash-fix-total")).to_contain_text("Do all 3 → risk drops to about ₹")
    expect(page.locator("#dash-profile")).to_be_visible()   # no turnover / people / type yet
    section.get_by_role("link", name="See action plan").click()
    expect(page.locator("#page-actions")).to_be_visible()
    assert errors == [], errors


def test_my_business_add_edit_details_delete_and_questions(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_page(page, server, "business")
    expect(page.locator("#mb-count")).to_have_text("11 systems")
    rows = page.locator("#mb-rows tr.mb-row")
    expect(rows).to_have_count(11)
    first = rows.first
    expect(first.locator(".pill")).not_to_be_empty()
    first.get_by_role("button", name="Threat check").click()
    expect(page.locator("#mb-rows tr.row-details").first).to_be_visible()
    expect(page.locator("#mb-rows tr.row-details").first.locator(".todo-box")).to_contain_text("What to do")

    form = page.locator("#mb-manual")
    page.click("#mb-picker-open")
    form.locator("#mb-sw-input").fill("Firef")
    page.locator("#mb-sw-list [role=option]", has_text="Mozilla — Firefox").click()
    form.locator("#mb-version").select_option("128")
    page.click("#mb-manual-save")   # importance not chosen yet: a clear message
    expect(page.locator("#mb-manual-result")).to_contain_text("Choose how important it is")
    form.locator("#mb-importance").select_option("high")
    form.locator("#mb-internet").select_option("no")
    form.locator("#mb-cost").select_option(index=2)
    page.click("#mb-manual-save")
    expect(page.locator("#mb-manual-result")).to_contain_text("Added Mozilla Firefox")
    expect(page.locator("#mb-count")).to_have_text("12 systems")
    added = page.locator("#mb-rows tr.mb-row", has_text="Mozilla Firefox")
    expect(added.locator(".mb-version")).to_have_text("128")
    expect(added.locator(".mb-tier")).to_have_text("High")
    expect(added.locator(".mb-internet")).to_have_text("No")
    saved = next(a for a in api(page, "/api/inventory")["assets"] if a["name"] == "Mozilla Firefox")
    size = api(page, "/api/v2/business/questions")["sizes"][1]
    assert saved["loss_likely_inr"] == size["likely_inr"]

    added.get_by_role("button", name="Edit").click()
    edit = page.locator("#mb-edit-form")
    version = edit.locator("#mb-edit-version-0")   # deep test: the same dropdown as Add manually, newest first
    expect(version).to_have_value("128")
    labels = version.locator("option").all_inner_texts()
    assert labels[0] == "I don't know" and labels[-1] == "Other version (type it)"
    version.select_option("115")
    edit.locator("#mb-edit-importance label", has_text="Low").click()
    page.click("#mb-edit-save")
    expect(page.locator("#mb-list-message")).to_contain_text("Saved changes to Mozilla Firefox")
    expect(added.locator(".mb-version")).to_have_text("115")
    expect(added.locator(".mb-tier")).to_have_text("Low")

    added.get_by_role("button", name="Delete").click()
    expect(page.locator("#mb-count")).to_have_text("11 systems")
    expect(page.locator("#mb-rows tr.mb-row", has_text="Mozilla Firefox")).to_have_count(0)

    page.click("#mb-questions-open")
    dialog = page.locator("#mb-questions")
    expect(dialog).to_be_visible()
    dialog.locator("[name=q-website]").select_option("wordpress")
    page.click("#mb-questions-save")
    expect(dialog).to_be_hidden()
    expect(page.locator("#mb-count")).to_have_text("12 systems")
    assert errors == [], errors


def test_csv_import_of_the_owner_file_saves_all_50_rows(server, page, tmp_path):  # noqa: F811
    errors = watch_errors(page)
    copy = tmp_path / "owner_upload_50.csv"
    shutil.copy(FIXTURES / "owner_upload_50.csv", copy)
    open_page(page, server, "business")
    expect(page.locator("#mb-count")).to_have_text("11 systems")
    page.click("#mb-upload-open")
    expect(page.locator("#mb-csv")).to_be_visible()
    page.set_input_files("#biz-upload-file", str(copy))
    page.click("#biz-upload-go")
    expect(page.locator("#biz-upload-preview")).to_be_visible(timeout=30000)
    summary = page.locator("#biz-preview-summary")
    expect(summary).to_contain_text("50 rows read")
    expect(summary).to_contain_text("0 need a fix")
    expect(page.locator("#biz-preview-save")).to_have_text("Save 50 systems")
    page.click("#biz-preview-save")
    result = page.locator("#biz-upload-result")
    expect(result).to_contain_text("Done:", timeout=60000)
    labels = page.locator("#biz-upload-steps li").all_inner_texts()
    for step in ("Uploading file", "Reading", "Checking rows", "Saving", "Done"):
        assert any(step in label for label in labels), (step, labels)
    assert page.locator("#biz-upload-steps li.is-done").count() == len(labels)
    expect(result).not_to_contain_text("not saved")
    assert len(api(page, "/api/inventory")["assets"]) == 61
    page.click("#mb-csv-close")
    expect(page.locator("#mb-count")).to_have_text("61 systems")
    assert errors == [], errors


def test_loss_simulation_chart_and_what_if(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_page(page, server, "simulation")
    expect(page.locator("#sim-full")).to_be_visible()
    expect(page.locator("#sim-expected")).to_contain_text("₹")
    expect(page.locator("#sim-bars .bar")).to_have_count(18)
    expect(page.locator("#sim-axis span")).to_have_count(4)
    boxes = page.locator("#sim-whatif-list input[type=checkbox]")
    expect(boxes.first).to_be_visible()
    new = page.locator("#sim-new")
    expect(new).to_contain_text("₹")
    before = api(page, "/api/v2/summary")["expected_loss"]
    boxes.first.check()
    page.wait_for_load_state("networkidle")
    expect(new).not_to_have_text("Working it out…")
    keys = [boxes.first.get_attribute("value")]
    after = page.evaluate("""keys => fetch('/api/v2/whatif', {method: 'POST', headers: {'Content-Type': 'application/json',
        'X-CSRF-Token': decodeURIComponent(document.cookie.split('; ').find(c => c.startsWith('crq_csrf=')).slice(9))},
        body: JSON.stringify({keys})}).then(r => r.json())""", keys)
    assert after["after"] < before
    expect(page.locator("#sim-limits li")).to_have_count(4)
    page.get_by_role("link", name="How we calculate").click()
    expect(page.locator("#page-howcalc")).to_be_visible()
    expect(page.locator("#hc-rows tr").first).to_be_visible()
    assert page.locator("#hc-rows tr").count() >= 12
    expect(page.locator("#hc-rows")).to_contain_text("Ransomware likelihood")
    expect(page.locator("#hc-result")).to_contain_text("expected")
    assert errors == [], errors


def test_action_plan_mark_done_and_undo(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_page(page, server, "actions")
    progress = page.locator("#ap-progress")
    expect(progress).to_contain_text("0 of")
    expect(page.locator("#ap-after")).to_contain_text("when all done")
    first = page.locator("#ap-tasks .task").first
    expect(first).to_have_class("card task is-open-first")
    expect(first.locator(".task-steps li").first).to_be_visible()
    name = first.locator(".task-name").inner_text()
    first.get_by_role("button", name="Mark done").click()
    expect(page.locator("#ap-message")).to_contain_text(f"Done: {name}")
    expect(progress).to_contain_text("1 of")
    done = page.locator("#ap-tasks .task.is-done")
    expect(done).to_have_count(1)
    done.locator("button", has_text="Done ✓").click()
    expect(progress).to_contain_text("0 of")
    assert errors == [], errors


def test_security_habits_done_changes_the_score(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_page(page, server, "habits")
    expect(page.locator("#hb-list .habit")).to_have_count(16)
    expect(page.locator("#hb-score")).to_have_text("0 / 100")
    card = page.locator("#hb-list .habit[data-key=pay_verify]")
    expect(card).to_contain_text("Phone to confirm bank-detail changes")
    card.locator("label", has_text="Done").click()
    expect(page.locator("#hb-message")).to_contain_text("done ✓")
    expect(page.locator("#hb-progress")).to_have_text("1 of 16 habits done")
    expect(page.locator("#hb-score")).not_to_have_text("0 / 100")
    assert api(page, "/api/v2/habits")["yes"] == 1
    assert errors == [], errors


def test_alerts_tabs_and_dismiss(server, stored_db, page):  # noqa: F811
    from sqlalchemy.orm import Session

    from app.clock import utcnow
    from app.db.models import Alert
    with Session(stored_db) as db:
        db.add(Alert(org_id=1, kind="kev", cve_id="CVE-2021-44228", title="t", created_at=utcnow(), detail=json.dumps(
            {"assets": [{"id": "EIS-WEB-01", "name": "Logistics Customer Portal", "software": ["Apache Log4j"], "label": "affected"}]})))
        db.commit()
    errors = watch_errors(page)
    open_page(page, server, "alerts")
    expect(page.locator("#page-alerts .tab")).to_have_count(4)
    alert = page.locator("#al-list .alert-card", has_text="CVE-2021-44228")
    expect(alert).to_be_visible()
    expect(alert.locator(".pill")).to_have_text("Act today")
    expect(page.locator("#nav-alert-badge")).to_have_text("1")
    page.locator("#page-alerts .tab", has_text="Act today").click()
    expect(alert).to_be_visible()
    alert.get_by_role("button", name="Dismiss").first.click()
    expect(page.locator("#al-message")).to_contain_text("Moved to Resolved")
    expect(page.locator("#nav-alert-badge")).to_be_hidden()
    page.locator("#page-alerts .tab", has_text="Resolved").click()
    expect(page.locator("#al-list .alert-card", has_text="CVE-2021-44228")).to_be_visible()
    page.locator("#page-alerts .tab", has_text="All").click()
    expect(page.locator("#al-list .alert-card", has_text="CVE-2021-44228")).to_have_count(0)
    assert errors == [], errors


def test_reports_summary_readiness_and_sent_before(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_page(page, server, "reports")
    expect(page.locator("#rp-quote")).to_contain_text("You could lose about ₹")
    expect(page.locator("#rp-quote")).to_contain_text("your risk drops to about ₹")
    expect(page.locator("#rp-ready .card")).to_have_count(3)
    expect(page.locator("#rp-ready")).to_contain_text("% ready")
    expect(page.locator("#rp-sent-empty")).to_be_visible()
    with page.context.expect_page() as opened:
        page.locator("#page-reports a", has_text="Preview").first.click()
    report = opened.value
    report.wait_for_load_state()
    expect(report.locator("#print")).to_be_visible()
    report.close()
    page.goto(server + "/#dashboard")
    open_page(page, server, "reports")
    expect(page.locator("#rp-sent tr").first).to_contain_text("Owner summary")
    assert errors == [], errors


def test_settings_profile_password_and_invite(server, page):  # noqa: F811
    errors = watch_errors(page)
    open_page(page, server, "settings")
    form = page.locator("#st-profile")
    expect(form.locator("[name=business_name]")).not_to_have_value("")
    form.locator("[name=sector]").select_option("it")
    form.locator("[name=turnover_inr]").fill("2,00,00,000")
    form.locator("[name=employees]").fill("6")
    form.locator("input[value=upi]").check()
    page.click("#st-profile-save")
    expect(page.locator("#st-profile-result")).to_contain_text("Saved ✓")
    expect(page.locator("#org-facts")).to_have_text("6 people · ₹2 crore turnover")
    profile = api(page, "/api/v2/profile")
    assert profile["employees"] == 6 and profile["turnover_inr"] == 20000000 and profile["payments"] == ["upi"]
    page.goto(server + "/#dashboard")
    expect(page.locator("#dash-full")).to_be_visible()
    expect(page.locator("#dash-profile")).to_be_hidden()   # the profile is complete now

    open_page(page, server, "settings")
    password = page.locator("#st-password")
    password.locator("[name=current_password]").fill(BROWSER_PASSWORD)
    password.locator("[name=new_password]").fill("short")
    page.click("#st-password-save")
    expect(page.locator("#st-password-result")).to_contain_text("at least 10 characters")
    password.locator("[name=new_password]").fill("a brand new long password")
    page.click("#st-password-save")
    expect(page.locator("#st-password-result")).to_contain_text("Password changed")

    expect(page.locator("#st-people .person")).not_to_have_count(0)
    page.click("#st-invite-go")
    expect(page.locator("#st-invite-result")).to_contain_text("/login?invite=")
    expect(page.locator("#st-2fa-state")).to_have_text("2-step login is off")
    page.click("#st-2fa-start")
    expect(page.locator("#st-2fa-setup")).to_be_visible()
    expect(page.locator("#st-2fa-secret")).not_to_be_empty()
    assert errors == [], errors


def test_dashboard_empty_state_with_no_systems(server, page):  # noqa: F811
    errors = watch_errors(page)
    page.goto(server + "/")
    page.wait_for_load_state("networkidle")   # the Dashboard has finished loading before the list is emptied
    ids = [a["id"] for a in api(page, "/api/inventory")["assets"]]
    for asset_id in ids:
        assert page.evaluate("""id => fetch('/api/inventory/assets/' + encodeURIComponent(id), {method: 'DELETE', headers:
            {'X-CSRF-Token': decodeURIComponent(document.cookie.split('; ').find(c => c.startsWith('crq_csrf=')).slice(9))}}).then(r => r.ok)""", asset_id)
    page.reload()
    expect(page.locator("#dash-empty")).to_be_visible()
    expect(page.locator("#dash-full")).to_be_hidden()
    open_page(page, server, "business")
    expect(page.locator("#mb-count")).to_have_text("0 systems")
    expect(page.locator("#mb-empty")).to_be_visible()
    open_page(page, server, "simulation")
    expect(page.locator("#sim-empty")).to_be_visible()
    assert errors == [], errors
