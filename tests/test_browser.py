"""S2-T3: a hidden (headless) browser adds, edits and deletes an asset end to end.

The app runs on a temporary database (stored_db) and a free port chosen by the computer
(port 0, allowed for isolated tests; the real app always uses 8002). No internet is used.
Needs Playwright and its Chromium: .venv/bin/python -m playwright install chromium
"""
import os
import re
import socket
import threading
import time
import urllib.request

import pytest
import uvicorn

import app.api.live as live
from app.auth import accounts, orgs

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")


# V2: the customer modules first, then the expert modules of the Advanced view. UI-W1: six customer modules
# (the approved wireframe): Alerts and Reports are one module, "Alerts & Reports"; #reports still opens it.
CUSTOMER_MODULES = ("home", "business", "actions", "habits", "alerts", "settings")
EXPERT_MODULES = ("assets", "weaknesses", "money", "protections", "plan", "history", "team", "glossary")   # V2-P4: Advanced view
MODULES = CUSTOMER_MODULES + EXPERT_MODULES
BROWSER_EMAIL, BROWSER_PASSWORD = "browser@example.in", "browser test password"


def advanced(page, on=True):
    """V2-P4: switch the Advanced view (expert modules) on or off, as the Settings checkbox does."""
    page.evaluate("on => window.crqSetAdvanced(on)", on)


def open_module(page, name):
    """UX-T1: the dashboard shows one module at a time; click its entry in the menu.
    V2-P4: an expert module needs the Advanced view, so it is switched on first."""
    if name in EXPERT_MODULES and not page.evaluate("document.body.classList.contains('advanced')"):
        advanced(page)
    page.click(f"#modules-nav a[data-module-link={name}]")
    playwright_api.expect(page.locator(f"#mod-{name}")).to_be_visible()


@pytest.fixture
def server(stored_db, monkeypatch):
    monkeypatch.setattr(live, "engine", stored_db)
    from sqlalchemy.orm import Session
    with Session(stored_db) as db:   # S7-T1: the dashboard needs a logged-in user
        user, _ = accounts.create_user(db, BROWSER_EMAIL, BROWSER_PASSWORD)
        orgs.place_new_user(db, user)   # S7-T2: the first account owns organisation 1 (the demo data)
    from app.main import app
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    for _ in range(200):
        try:
            urllib.request.urlopen(base + "/health/live", timeout=1)
            break
        except OSError:
            time.sleep(0.05)
    yield base
    server.should_exit = True
    thread.join(timeout=10)
    sock.close()


@pytest.fixture
def page(server):
    """A browser that has logged in through the login page (S7-T1)."""
    with playwright_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as problem:   # browser not downloaded yet
            pytest.skip(f"Chromium for Playwright is missing ({problem.__class__.__name__}); run: python -m playwright install chromium")
        page = browser.new_page()
        page.on("dialog", lambda dialog: dialog.accept())   # "Delete …?" confirmation
        page.goto(server + "/login")
        page.fill("[name=email]", BROWSER_EMAIL)
        page.fill("[name=password]", BROWSER_PASSWORD)
        page.click("#login-button")
        page.wait_for_url(server + "/")
        yield page
        browser.close()


def test_browser_add_edit_delete_asset(server, page):
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "assets")
    rows = page.locator("#inventory-rows tr")
    expect(rows).to_have_count(11)

    # Add
    page.click("#add-asset")
    form = page.locator("#asset-form")
    form.locator("[name=name]").fill("Reception PC")
    form.locator("[name=asset_type]").fill("desktop")
    form.locator("[name=criticality_tier]").select_option("medium")
    form.locator("[name=loss_low_inr]").fill("50,000")
    form.locator("[name=loss_likely_inr]").fill("1,00,000")
    form.locator("[name=loss_high_inr]").fill("4,00,000")
    software = page.locator("#software-rows .software-row").first
    software.locator("[name=vendor]").fill("Microsoft")
    software.locator("[name=product]").fill("Windows")
    software.locator("[name=version]").fill("11 23H2")
    form.locator("button[type=submit]").click()
    expect(form).to_be_hidden()
    expect(rows).to_have_count(12)
    added = page.locator("#inventory-rows tr", has_text="Reception PC")
    expect(added).to_contain_text("Microsoft Windows 11 23H2")
    expect(added).to_contain_text("₹50,000 · ₹1,00,000 · ₹4,00,000")
    expect(added).to_contain_text("manual")
    expect(page.locator("#asset-count")).to_have_text("12 assets")   # the risk table updated too

    # A wrong edit shows the error and saves nothing
    added.get_by_role("button", name="Edit").click()
    form.locator("[name=loss_low_inr]").fill("9,00,000")
    form.locator("button[type=submit]").click()
    expect(page.locator("#asset-form-messages")).to_contain_text("loss_low (9,00,000) is bigger than loss_high (4,00,000)")

    # Edit
    form.locator("[name=loss_low_inr]").fill("50,000")
    form.locator("[name=name]").fill("Reception PC (front desk)")
    form.locator("button[type=submit]").click()
    expect(form).to_be_hidden()
    expect(page.locator("#inventory-rows")).to_contain_text("Reception PC (front desk)")

    # Delete
    page.locator("#inventory-rows tr", has_text="Reception PC").get_by_role("button", name="Delete").click()
    expect(rows).to_have_count(11)
    expect(page.locator("#inventory-rows")).not_to_contain_text("Reception PC")


def test_browser_questionnaire_adds_self_reported_asset(server, page):
    """S2-T4: answering one question in the browser adds a self-reported asset."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "assets")
    expect(page.locator("#inventory-rows tr")).to_have_count(11)
    expect(page.locator("#quality-coverage")).to_have_text("Coverage 100%")     # S2-T5 panel
    page.locator("#questionnaire summary").click()
    page.locator("select[name=tally]").select_option("prime5")
    page.locator("#questionnaire-form button[type=submit]").click()
    expect(page.locator("#questionnaire-result")).to_contain_text("Added 1 self-reported asset(s): Accounts computer (Tally)")
    row = page.locator("#inventory-rows tr", has_text="Accounts computer (Tally)")
    expect(row).to_contain_text("self-reported")
    expect(row).to_contain_text("Tally Solutions TallyPrime 5")
    expect(row).to_contain_text("no estimate yet")
    # S2-T5: the new asset has no loss estimate, so 11 of 12 assets are complete.
    expect(page.locator("#quality-coverage")).to_have_text("Coverage 92%")
    expect(page.locator("#quality-summary")).to_contain_text("1 asset(s) without a loss estimate")
    expect(page.locator("#quality-todo")).to_contain_text("Accounts computer (Tally): add a loss estimate")


def test_browser_software_table_flow(server, page):
    """S2-T6: add rows from the catalogue, with "I don't know" and by hand; edit one, delete one."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "assets")
    rows = page.locator("#sw-rows tr")
    expect(rows).to_have_count(12)
    expect(page.locator("#quality-summary")).to_contain_text('(0 "I don\'t know", 0 left blank)')

    # 1. A catalogue product: typing shows suggestions, picking one fills the company and suggests versions.
    page.click("#sw-add")
    new = page.locator("#sw-new-rows tr")
    first = new.nth(0)
    first.locator("[name=asset_id]").select_option(label="Logistics Customer Portal")
    first.locator("[name=product]").press_sequentially("tal")
    expect(page.locator("#catalogue-list option[value=TallyPrime]")).to_have_count(1)
    first.locator("[name=product]").fill("TallyPrime")
    expect(first.locator("[name=vendor]")).to_have_value("Tally Solutions")
    expect(first.locator("[name=version]")).to_have_value("")               # never pre-filled
    expect(first.locator("datalist option[value='4.1']")).to_have_count(1)  # a suggestion only
    first.locator("[name=version]").fill("4.1")

    # 2. "I don't know my version"
    page.click("#sw-add-another")
    second = new.nth(1)
    second.locator("[name=asset_id]").select_option(label="Logistics Customer Portal")
    second.locator("[name=product]").fill("Windows")
    expect(second.locator("[name=vendor]")).to_have_value("Microsoft")
    second.locator("[name=version_unknown]").check()
    expect(second.locator("[name=version]")).to_be_disabled()

    # 3. A program that isn't in the list, typed by hand
    page.click("#sw-add-another")
    third = new.nth(2)
    third.locator("[name=asset_id]").select_option(label="Logistics Customer Portal")
    third.locator("[name=vendor]").fill("Ravi Infotech")
    third.locator("[name=product]").fill("Billing Pro")
    third.locator("[name=version]").fill("2.3")

    page.click("#sw-save-all")
    expect(page.locator("#sw-messages")).to_contain_text("Saved 3 software row(s).")
    expect(rows).to_have_count(15)
    expect(new).to_have_count(0)
    windows = page.locator("#sw-rows tr", has_text="Windows").filter(has_text="Logistics Customer Portal")
    expect(windows).to_contain_text("I don't know")
    expect(page.locator("#sw-rows tr", has_text="Billing Pro")).to_contain_text("not in list")
    expect(page.locator("#sw-rows tr", has_text="TallyPrime")).to_contain_text("manual")
    expect(page.locator("#quality-summary")).to_contain_text('(1 "I don\'t know", 0 left blank)')
    expect(page.locator("#inventory-rows")).to_contain_text("Tally Solutions TallyPrime 4.1")   # asset table updated

    # 4. Edit one row
    page.locator("#sw-rows tr", has_text="TallyPrime").get_by_role("button", name="Edit").click()
    editing = page.locator("#sw-rows tr.sw-edit")
    editing.locator("[name=version]").fill("5.0")
    editing.get_by_role("button", name="Save").click()
    expect(page.locator("#sw-rows tr", has_text="TallyPrime")).to_contain_text("5.0")
    expect(page.locator("#inventory-rows")).to_contain_text("Tally Solutions TallyPrime 5.0")

    # 5. Delete one row
    page.locator("#sw-rows tr", has_text="Billing Pro").get_by_role("button", name="Delete").click()
    expect(rows).to_have_count(14)
    expect(page.locator("#sw-rows")).not_to_contain_text("Billing Pro")


def test_browser_software_table_needs_a_version_choice(server, page):
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "assets")
    # Wait until the asset list has loaded (on a busy computer the click could come first: seen once in S7-T1).
    expect(page.locator("#sw-asset-filter option")).to_have_count(12)
    page.click("#sw-add")
    row = page.locator("#sw-new-rows tr").first
    row.locator("[name=asset_id]").select_option(label="Logistics Customer Portal")
    row.locator("[name=product]").fill("WordPress")
    page.click("#sw-save-all")
    expect(page.locator("#sw-messages")).to_contain_text("WordPress: pick a version, type one, or choose")
    expect(page.locator("#sw-rows tr")).to_have_count(12)



def test_browser_click_a_finding_shows_its_evidence(server, stored_db, page):
    """S3-T6: the findings card lists Log4Shell on the portal; clicking it shows the evidence."""
    import json
    import os
    from pathlib import Path

    from sqlalchemy.orm import Session

    import app.services.assessment as assessment
    from app.intel.ranges import load_nvd
    with Session(stored_db) as db:
        load_nvd(db, json.loads((Path(__file__).parent / "fixtures" / "feeds" / "nvd_log4shell.json").read_text()))
        db.commit()
        assessment.recalculate_risk(db)
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "weaknesses")
    row = page.locator("#finding-rows tr", has_text="CVE-2021-44228")
    expect(row).to_contain_text("Affected")
    expect(page.locator("#finding-counts")).to_contain_text("1 affected")
    row.click()
    evidence = page.locator("#finding-evidence")
    expect(evidence).to_be_visible()
    expect(evidence).to_contain_text("2.14.1 is inside from 2.13.0 (including) up to 2.15.0 (excluding)")
    expect(evidence).to_contain_text("cpe:2.3:a:apache:log4j")
    expect(evidence).to_contain_text("exactly 2.0-beta9")
    expect(evidence).to_contain_text("λ = ")   # S4-T1: the finding's yearly rate and how it was built
    expect(page.locator("#not-checked-title")).to_contain_text("11 software item(s)")
    expect(page.locator("#quality-summary")).to_contain_text("0 unconfirmed CVE match(es)")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):   # optional screenshot for docs/evidence
        page.locator("#findings").screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "S3-T6-findings.png"))


def test_browser_scenarios_card_shows_defaults_and_edits(server, page):
    """S4-T2: five non-CVE scenarios, labelled "Default"; editing one marks it "Your values"."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "money")
    rows = page.locator("#scenario-rows tr")
    expect(rows).to_have_count(6)   # R1-B: + payment fraud
    phishing = page.locator("#scenario-rows tr[data-key=phishing]")
    expect(phishing).to_contain_text("Default")
    phishing.get_by_role("button", name="Edit").click()
    page.locator(".scenario-edit input[name=lambda]").fill("1.5")
    page.locator(".scenario-edit").get_by_role("button", name="Save").click()
    expect(phishing).to_contain_text("Your values")
    expect(phishing).to_contain_text("1.5")
    phishing.get_by_role("button", name="Edit").click()
    page.locator(".scenario-edit").get_by_role("button", name="Back to defaults").click()
    expect(phishing).to_contain_text("Default")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.locator("#scenarios").screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "S4-T2-scenarios.png"))


def test_browser_controls_mfa_lowers_stolen_password(server, page):
    """S4-T3: ticking MFA applies × 0.3 to the stolen-password scenario, shown on the scenario row."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "protections")
    stolen = page.locator("#scenario-rows tr[data-key=stolen_credentials]")
    expect(stolen).to_contain_text("0.3")
    mfa = page.locator("#controls-list li[data-key=mfa]")
    expect(mfa).to_contain_text("stolen password: how often ×")
    mfa.locator("input[type=checkbox]").check()
    expect(mfa).to_contain_text("applied")
    expect(stolen).to_contain_text("0.09")
    expect(stolen).to_contain_text("mfa: how often × 0.3")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.locator("#controls").screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "S4-T3-controls.png"))
    mfa.locator("input[type=checkbox]").uncheck()
    expect(stolen).not_to_contain_text("mfa: how often")


def test_browser_snapshot_saved_and_rechecked(server, page):
    """S4-T4: save two snapshots; both are listed newest first and each re-check gives the same numbers."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "history")
    expect(page.locator("#assessment-rows")).to_contain_text("No snapshots yet")
    page.locator("#save-assessment").click()
    expect(page.locator("#assessment-message")).to_contain_text("Saved snapshot #1")
    page.locator("#save-assessment").click()
    rows = page.locator("#assessment-rows tr")
    expect(rows).to_have_count(2)
    expect(rows.first).to_contain_text("#2")
    rows.last.get_by_role("button", name="Re-check").click()
    expect(rows.last).to_contain_text("same numbers ✓")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.locator("#history").screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "S4-T4-snapshots.png"))


def test_browser_convergence_headline_shows_plus_minus(server, page):
    """S4-T5: the expected loss is shown as "₹… lakh ± … lakh", never to the rupee."""
    expect = playwright_api.expect
    page.goto(server)
    expect(page.locator("#kpi-ale")).to_contain_text("±")
    expect(page.locator("#kpi-ale")).to_contain_text("lakh")
    expect(page.locator("#kpi-ale-hint")).to_contain_text("wobble from randomness")


def test_browser_sensitivity_tornado_appears_for_a_snapshot(server, page):
    """S4-T6: after saving a snapshot the tornado chart appears with its top input named."""
    expect = playwright_api.expect
    page.set_viewport_size({"width": 1200, "height": 900})
    page.goto(server)
    open_module(page, "history")
    expect(page.locator("#tornado-note")).to_contain_text("Save a snapshot")
    page.locator("#save-assessment").click()
    expect(page.locator("#tornado-note")).to_contain_text("Top:")
    open_module(page, "money")
    expect(page.locator("#tornado-box")).to_be_visible()
    expect(page.locator("#tornado-title")).to_contain_text("Snapshot #1")
    open_module(page, "history")
    page.locator("#assessment-rows tr").first.get_by_role("button", name="Tornado").click()
    expect(page.locator("#tornado-box")).to_be_visible()   # the button opens Money at risk at the chart
    expect(page.locator("#tornado-title")).to_contain_text("Snapshot #1")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.locator("#sensitivity").screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "S4-T6-sensitivity.png"))


def test_browser_explain_every_number(server, page):
    """S4-T7: every ₹ figure on the dashboard is clickable and opens an explanation; none is left out.
    UX-T1: one module is shown at a time, so every module is opened and checked in turn."""
    expect = playwright_api.expect
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    open_module(page, "history")
    page.locator("#save-assessment").click()
    expect(page.locator("#assessment-rows tr")).to_have_count(1)
    expect(page.locator("#tornado-note")).to_contain_text("Top:")
    expect(page.locator("#inventory-rows tr")).to_have_count(11)
    panel = page.locator("#explain-panel")
    seen_total, clicked = 0, 0
    for module in MODULES:
        open_module(page, module)
        if module == "money":
            expect(page.locator("#tornado-box")).to_be_visible()
        unexplained = page.evaluate("""() => {
            // V2: the customer modules (.customer) show plain ₹ words on purpose; the maths stays in the expert view.
            const skip = '#explain-panel, .hint, footer, label, input, option, #tornado-note, .findings-hint, #controls, #questionnaire, #import-result, .help-box, .glossary, .customer';
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            const bad = [];
            let seen = 0;
            while (walker.nextNode()) {
                const node = walker.currentNode;
                const parent = node.parentElement;
                if (!/₹\\s?\\d/.test(node.textContent) || !parent || parent.closest(skip) || parent.offsetParent === null) continue;
                seen += 1;
                if (!parent.closest('[data-explain]')) bad.push(node.textContent.trim());
            }
            return {bad, seen};
        }""")
        assert unexplained["bad"] == [], (module, unexplained)
        seen_total += unexplained["seen"]
        figures = page.locator(f"#mod-{module} [data-explain]")
        for index in range(figures.count()):
            figure = figures.nth(index)
            if not figure.is_visible():
                continue
            figure.scroll_into_view_if_needed()
            figure.click()
            expect(panel).to_be_visible()
            expect(panel).to_contain_text("Formula")
            expect(panel).not_to_contain_text("Could not explain")
            page.locator("#explain-close").click()
            expect(panel).to_be_hidden()
            clicked += 1
    assert seen_total > 40 and clicked > 40, (seen_total, clicked)
    open_module(page, "money")
    page.locator("#kpi-ale").click()
    expect(panel).to_contain_text("sum of every asset's expected loss")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "S4-T7-explain-company.png"))
        page.locator("#explain-close").click()
        open_module(page, "weaknesses")
        page.locator("#assets tr").first.locator("[data-explain]").first.click()
        expect(panel).to_contain_text("hand check")
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "S4-T7-explain-asset.png"))


def test_browser_auth_login_shows_user_and_logout_locks_the_dashboard(server, page):
    """S7-T1: the page shows who is logged in; after "Log out" the dashboard sends you to the login page."""
    expect = playwright_api.expect
    page.goto(server)
    expect(page.locator("#user-email")).to_have_text(BROWSER_EMAIL)
    page.click("#logout")
    page.wait_for_url(server + "/login")
    page.goto(server)
    page.wait_for_url(server + "/login")   # logged out: the dashboard redirects
    page.fill("[name=email]", BROWSER_EMAIL)
    page.fill("[name=password]", "not the password")
    page.click("#login-button")
    expect(page.locator("#login-message")).to_have_text("e-mail or password is wrong")


def test_browser_isolation_owner_sees_people_and_makes_an_invite(server, page):
    """S7-T2: the owner's People card lists members and makes a one-time invite code; a viewer can't see it."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "settings")
    expect(page.locator("#user-role")).to_have_text("owner")
    expect(page.locator("#member-rows")).to_contain_text(BROWSER_EMAIL)
    page.locator("#invite-form select[name=role]").select_option("viewer")
    page.locator("#invite-form button[type=submit]").click()
    expect(page.locator("#people-message")).to_contain_text("Invite link for a viewer")
    code = page.locator("#people-message").inner_text().split("invite=")[1].split(" ")[0]
    viewer = page.context.browser.new_page()
    viewer.goto(server + "/login?invite=" + code)   # R1-C / FIX-M3: the invite link fills the (hidden) code in
    viewer.fill("[name=email]", "new-viewer@example.in")
    viewer.fill("[name=password]", "viewer password 1")
    viewer.click("#signup-button")
    viewer.wait_for_url(server + "/")
    expect(viewer.locator("#user-role")).to_have_text("viewer")
    expect(viewer.locator("#people")).to_be_hidden()
    expect(viewer.locator("#inventory-rows tr")).to_have_count(11)   # same org: same data, read only


def test_browser_planner_picks_fixes_within_the_budget(server, page):
    """S7-T3: add two fix options, enter a budget, see "Spend ₹… → reduce expected loss by ₹…" and the assumptions."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "plan")
    form = page.locator("#plan-option-form")
    for name, cost, label in (("Patch Log4j on the portal", "40,000", "CVE-2021-44228 on Logistics Customer Portal"),
                              ("Patch the VPN", "60,000", "CVE-2023-4966 on")):
        form.locator("[name=name]").fill(name)
        form.locator("[name=cost_inr]").fill(cost)
        form.locator("summary", has_text="CVEs it fixes").click()
        form.get_by_label(label).check()
        form.locator("button[type=submit]").click()
        expect(page.locator("#plan-options")).to_contain_text(name)
        form.locator("summary", has_text="CVEs it fixes").click()
    page.locator("#plan-form [name=budget]").fill("50,000")
    page.locator("#plan-form button[type=submit]").click()
    expect(page.locator("#plan-headline")).to_contain_text("→ reduce expected loss by ₹")
    expect(page.locator("#plan-chosen li")).to_have_count(1)
    expect(page.locator("#plan-assumptions")).to_contain_text("same random numbers")
    expect(page.locator("#plan-assets tr")).to_have_count(1)


def test_browser_report_prints_to_a4_pdf(server, page, tmp_path):
    """S7-T4: the report opens from the top bar and prints to A4 pages with the "Not assessed" section."""
    expect = playwright_api.expect
    page.goto(server)
    advanced(page)   # V2-P4: the expert report link is part of the Advanced view
    page.goto(server + "/report")   # FIX-M3: the header button is gone; Alerts & Reports has it
    for heading in ("1. Summary", "2. Top risks", "3. Fix plan", "4. Not assessed", "5. Assumptions", "6. Data dates"):
        expect(page.locator("h2", has_text=heading)).to_be_visible()
    page.emulate_media(media="print")
    expect(page.locator("#print")).to_be_hidden()   # the button is not printed
    pdf = page.pdf(format="A4", print_background=True)
    assert pdf.startswith(b"%PDF")
    sizes = set(re.findall(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf))
    assert sizes and all(abs(float(w) - 595.9) < 1 and abs(float(h) - 842.9) < 1 for w, h in sizes)   # A4 in points


def test_browser_compare_two_snapshots_shows_change_per_asset(server, page):
    """S7-T5: save a snapshot, add patching, save again, compare: the ₹ change per asset and why."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "history")
    page.locator("#save-assessment").click()
    expect(page.locator("#assessment-message")).to_contain_text("Saved snapshot #1")
    open_module(page, "protections")
    page.locator("#controls-list li[data-key=patching] input[type=checkbox]").check()
    expect(page.locator("#controls-list li[data-key=patching]")).to_contain_text("applied")
    open_module(page, "history")
    page.locator("#save-assessment").click()
    expect(page.locator("#assessment-message")).to_contain_text("Saved snapshot #2")
    page.locator("#compare-form button[type=submit]").click()
    expect(page.locator("#compare-headline")).to_contain_text("Expected loss per year down")
    expect(page.locator("#compare-rows tr")).to_have_count(11)
    expect(page.locator("#compare-rows tr").first.locator("td.is-down")).to_be_visible()
    expect(page.locator("#compare-notes")).to_contain_text("protections (controls) changed")


def test_browser_backup_made_and_drilled_from_the_screen(server, page):
    """S7-T7: the installation owner makes a backup; it is restored on a copy and listed as drilled."""
    expect = playwright_api.expect
    page.goto(server)
    advanced(page)   # FIX-M3: backups are part of the Expert view
    open_module(page, "settings")
    page.click("#make-backup")
    expect(page.locator("#people-message")).to_contain_text("restore drill passed")
    expect(page.locator("#backup-list li")).to_have_count(1)
    expect(page.locator("#backup-list")).to_contain_text("restore drill OK ✓")


def test_browser_audit_edit_an_asset_then_see_it_in_the_log(server, page):
    """S7-T8: edit an asset, then the audit log shows who changed what."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "assets")
    page.locator("#inventory-rows tr", has_text="Sales CRM").get_by_role("button", name="Edit").click()
    page.locator("#asset-form [name=owner]").fill("Meera")
    page.locator("#asset-form button[type=submit]").click()
    expect(page.locator("#asset-form")).to_be_hidden()
    open_module(page, "team")
    page.click("#audit-refresh")
    first = page.locator("#audit-rows tr").first
    expect(first).to_contain_text("asset.edit")
    expect(first).to_contain_text(BROWSER_EMAIL)
    expect(first).to_contain_text('owner: null → "Meera"')


def test_browser_totp_set_up_log_out_and_log_in_with_a_code(server, page):
    """S7-T9: turn on 2FA from the Security card (the test computes the code from the secret, like a phone
    app would), see the 10 recovery codes, log out, then log in with password + code."""
    import pyotp
    expect = playwright_api.expect
    page.goto(server)
    page.goto(server + "/#security")
    page.click("#twofa-start")
    expect(page.locator("#twofa-qr")).to_have_attribute("src", re.compile(r"^data:image/svg\+xml"))
    secret = page.locator("#twofa-secret").inner_text().replace(" ", "")
    totp = pyotp.TOTP(secret)
    page.fill("#twofa-enable-form [name=code]", totp.now())
    page.click("#twofa-enable-form button[type=submit]")
    expect(page.locator("#twofa-codes li")).to_have_count(10)
    expect(page.locator("#twofa-status")).to_contain_text("ON")

    page.click("#logout")
    page.wait_for_url(server + "/login")
    page.fill("[name=email]", BROWSER_EMAIL)
    page.fill("[name=password]", BROWSER_PASSWORD)
    page.click("#login-button")
    expect(page.locator("#code-form")).to_be_visible()
    page.fill("#code-form [name=code]", "000000" if totp.now() != "000000" else "111111")
    page.click("#code-button")
    expect(page.locator("#code-message")).to_contain_text("wrong")
    # The code of the NEXT 30 seconds: always newer than the one used for setup (no replay), and +1 step is allowed.
    page.fill("#code-form [name=code]", totp.at(time.time() + 30))
    page.click("#code-button")
    page.wait_for_url(server + "/")
    expect(page.locator("#user-email")).to_have_text(BROWSER_EMAIL)


def test_browser_explainer_plain_words_with_the_ai_off(server, page):
    """S8-T3: "In plain words" on a CVE opens the panel with template text and the facts' sources
    (the local AI is unreachable in tests, so the app falls back and keeps working)."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "weaknesses")
    row = page.locator("#assets tr", has_text="Logistics Customer Portal")
    row.get_by_role("button", name="In plain words").first.click()
    panel = page.locator("#explain-panel")
    expect(panel).to_contain_text("In plain words: CVE-2021-44228")
    expect(panel).to_contain_text("Logistics Customer Portal runs Apache Log4j 2.14.1")
    expect(panel).to_contain_text("Template text")
    expect(panel).to_contain_text("FIRST EPSS")



def test_browser_modules_each_has_help_and_content(server, page):
    """UX-T1: every module opens from the menu, starts with a "What is this? / What should I do here?" box and
    shows content (or an empty state that says what to do). Refresh keeps the module; ⓘ links open the glossary."""
    expect = playwright_api.expect
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    expect(page.locator("#mod-home")).to_be_visible()   # no address: the Dashboard
    shots = os.getenv("CRQ_EVIDENCE_SHOTS")
    for module in MODULES:
        open_module(page, module)
        expect(page).to_have_url(f"{server}/#{module}")
        assert page.locator(".module:visible").count() == 1
        if module not in ("alerts", "settings"):   # FIX-M3: these two pages are short and plain, no help box
            box = page.locator(f"#mod-{module} .help-box")
            expect(box).to_contain_text("What is this?")
            expect(box).to_contain_text("What should I do here?")
        cards = page.locator(f"#mod-{module} .card:visible")
        assert cards.count() >= 1, module
        assert len(page.locator(f"#mod-{module}").inner_text()) > 300, module   # FIX-M2: help is folded
        expect(page.locator(f"#modules-nav a[data-module-link={module}]")).to_have_attribute("aria-current", "page")
        if shots:
            page.wait_for_timeout(300)
            page.screenshot(path=os.path.join(shots, f"UX-T1-{module}.png"), full_page=True)
    page.reload()   # hash routing: refresh keeps the module
    expect(page.locator("#mod-glossary")).to_be_visible()
    open_module(page, "money")
    page.locator("#mod-money .help-box a.info[href='#term-monte-carlo']").click()
    expect(page.locator("#mod-glossary")).to_be_visible()
    expect(page.locator("#term-monte-carlo")).to_be_in_viewport()
    for term in ("cve", "kev", "epss", "cvss", "lambda", "p95", "snapshot"):
        expect(page.locator(f"#term-{term}")).to_have_count(1)
    page.goto(server + "/#security")   # an old card address opens the module that holds it
    expect(page.locator("#mod-settings")).to_be_visible()
    # Empty states say what to do next.
    open_module(page, "history")
    expect(page.locator("#assessment-rows")).to_contain_text("click \"Save a snapshot now\"")
    open_module(page, "plan")
    expect(page.locator("#plan-options")).to_contain_text("No fix options yet →")


def test_browser_getting_started_checklist_ticks_itself(server, page):
    """UX-T1: the Dashboard checklist ticks steps from real data (demo assets exist; snapshot and controls don't yet)."""
    expect = playwright_api.expect
    page.goto(server)
    expect(page.locator("#dash-likely")).to_contain_text("₹")
    step = lambda key: page.locator(f"#checklist li[data-step='{key}']")
    expect(step("assets")).to_have_attribute("data-done", "true")
    for key in ("controls", "snapshot", "2fa"):
        expect(step(key)).to_have_attribute("data-done", "false")
    expect(step("alerts")).to_be_hidden()   # FIX-M3: this CRQ can't send e-mail / Telegram, so no such step
    expect(page.locator("#checklist-progress")).to_have_text("1 of 4 steps done")
    step("snapshot").get_by_role("link").click()
    expect(page.locator("#mod-alerts")).to_be_visible()   # UI-W1: #reports is part of Alerts & Reports
    expect(page.locator("#progress-card")).to_be_visible()
    page.locator("#progress-save").click()
    expect(page.locator("#progress-message")).to_contain_text("Today's check is saved")
    open_module(page, "protections")
    page.locator("#controls-list li[data-key=mfa] input[type=checkbox]").check()
    expect(page.locator("#controls-list li[data-key=mfa]")).to_contain_text("applied")
    open_module(page, "home")
    expect(step("snapshot")).to_contain_text("Done ✓")
    expect(step("controls")).to_contain_text("Done ✓")
    expect(page.locator("#checklist-progress")).to_have_text("3 of 4 steps done")


def test_browser_modules_work_on_a_phone_and_by_keyboard(server, page):
    """UX-T1: at 390 px the menu sits on top, nothing scrolls sideways, and Tab + Enter opens a module."""
    expect = playwright_api.expect
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(server)
    for module in MODULES:
        open_module(page, module)
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= 390, (module, width)
    nav_box = page.locator("#modules-nav").bounding_box()
    main_box = page.locator("#main").bounding_box()
    assert nav_box["y"] < main_box["y"]   # menu above the content
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        open_module(page, "home")
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "UX-T1-phone-home.png"))
    page.locator("#modules-nav a[data-module-link=actions]").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#mod-actions")).to_be_visible()
    expect(page.locator("#mod-actions-title")).to_be_focused()   # focus moves to the new module's heading


def test_browser_v2_dashboard_says_how_safe_in_plain_words(server, page):
    """V2-P1: the Dashboard shows a risk level, one ₹ line and three cards; no P50 / P95 / λ."""
    expect = playwright_api.expect
    page.goto(server)
    expect(page.locator("#dash-level")).to_have_attribute("data-level", re.compile("^(Low|Medium|High)$"))
    expect(page.locator("#dash-likely")).to_contain_text("₹")
    expect(page.locator("#dash-rule")).to_contain_text("turnover")
    expect(page.locator("#dash-biggest")).to_contain_text("a year on average")
    expect(page.locator("#dash-quick")).to_contain_text("₹")
    assert page.locator("#dash-recent li").count() >= 1
    text = page.locator("#mod-home").inner_text()
    for word in ("P95", "P50", "λ", "CVE"):
        assert word not in text, word
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P1-dashboard.png"), full_page=True)


def test_browser_v2_my_business_wizard_adds_things_with_their_cost(server, page):
    """V2-P1: the simple-questions wizard creates assets with software and a Small / Medium / Large / own ₹ cost."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "business")
    expect(page.locator("#biz-rows tr")).to_have_count(11)   # the demo data
    page.locator("#biz-start").click()
    expect(page.locator("#biz-step-count")).to_have_text(re.compile(r"Question 1 of \d+"))
    page.locator("#biz-wizard [name=turnover_inr]").fill("3,00,00,000")   # R1-B: the first step asks the turnover as a number
    page.get_by_label("1,000 to 10,000").check()                # and the records kept
    page.locator("#biz-next").click()
    page.get_by_label("WordPress", exact=True).check()   # website
    # RISK-T2: with a turnover the sizes follow it (Large = 5% of ₹3 crore = ₹15 lakh); R1-B: a website starts as Small
    expect(page.locator("[data-step=website] input[name=loss-website][value=small]")).to_be_checked()
    expect(page.locator("[data-step=website]")).to_contain_text("Large: about ₹15 lakh")
    page.locator("[data-step=website] input[name=loss-website][value=large]").check()
    page.locator("#biz-next").click()
    page.get_by_label("TallyPrime", exact=True).check()   # accounting
    page.locator("[data-step=accounting] input[name=loss-accounting][value=custom]").check()
    page.locator("[name=amount-accounting]").fill("3,00,000")
    page.locator("#biz-back").click()
    expect(page.locator("[data-step=website]")).to_be_visible()   # Back keeps the answers
    expect(page.get_by_label("WordPress", exact=True)).to_be_checked()
    page.locator("#biz-next").click()
    while page.locator("#biz-next").is_visible():
        page.locator("#biz-next").click()
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P1-wizard-last-step.png"), full_page=True)
    page.locator("#biz-finish").click()
    expect(page.locator("#biz-result")).to_contain_text("Added ✓ Company website, Accounts computer")
    expect(page.locator("#biz-rows tr")).to_have_count(13)
    website = page.locator("#biz-rows tr", has_text="Company website")
    expect(website).to_contain_text("WordPress")
    expect(website).to_contain_text("Large")
    expect(website).to_contain_text("about ₹15 lakh")
    expect(page.locator("#biz-rows tr", has_text="Accounts computer")).to_contain_text("about ₹3 lakh")
    open_module(page, "home")
    expect(page.locator("#dash-rule")).to_contain_text("about ₹3 crore, your figure")
    expect(page.locator("#dash-recent")).to_contain_text("My Business questions")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        open_module(page, "business")
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P1-my-business.png"), full_page=True)


def test_browser_v2_my_business_upload_a_list(server, page, tmp_path):
    """V2-P1: "Upload a list" uses the same CSV import as before; a bad file saves nothing and says why."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "business")
    page.locator("#biz-tab-csv").click()   # UI-W1: the "Upload a list" tab
    good = tmp_path / "list.csv"
    good.write_text("asset_name,asset_type,criticality,internet_facing,owner,loss_low_inr,loss_likely_inr,loss_high_inr,vendor,product,version\n"
                    "Shop counter PC,desktop,high,no,,,,,Microsoft,Windows,10\n")
    page.locator("#biz-upload-file").set_input_files(str(good))
    page.locator("#biz-upload button[type=submit]").click()
    page.locator("#biz-preview-save").click()   # CSV-1: a preview first, then save
    expect(page.locator("#biz-upload-result")).to_contain_text("Done: 1 system saved")
    expect(page.locator("#biz-rows")).to_contain_text("Shop counter PC")
    expect(page.locator("#biz-rows tr", has_text="Shop counter PC").locator(".status")).to_have_text("Out of support")   # R1-A: Windows 10, never "up to date"
    page.locator("#biz-rows tr", has_text="Shop counter PC").get_by_role("button", name="Delete Shop counter PC").click()
    expect(page.locator("#biz-list-message")).to_contain_text("Shop counter PC deleted")
    expect(page.locator("#biz-rows")).not_to_contain_text("Shop counter PC")


def test_browser_v2_action_plan_budget_details_and_mark_done(server, page):
    """V2-P2: a ranked to-do list with cost, time and ₹ saved; a budget marks what fits; Details reveals the CVE
    IDs; Mark done moves a task to Done (a protection task answers that habit "yes"); Undo puts it back."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "actions")
    rows = page.locator("#action-rows > li")   # UI-W2: task cards
    expect(rows.first).to_contain_text("₹")
    count = rows.count()
    assert count >= 6
    log4j = page.locator("#action-rows > li", has_text="Log4j")
    expect(log4j.locator(".action-details")).to_be_hidden()
    expect(log4j.locator("code", has_text="CVE-2021-44228")).to_be_hidden()   # hidden until Details
    log4j.get_by_role("button", name="How to do it").click()
    expect(log4j.locator("code", has_text="CVE-2021-44228")).to_be_visible()
    page.locator("#action-budget-form input[name=budget]").fill("20,000")
    page.locator("#action-budget-form button[type=submit]").click()
    expect(page.locator("#action-budget-result")).to_contain_text("With ₹20,000")
    assert page.locator("#action-rows .action-tag").count() >= 1
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P2-action-plan.png"), full_page=True)
    page.locator("#action-budget-clear").click()
    expect(page.locator("#action-budget-result")).to_have_text("")
    mfa = page.locator("#action-rows > li", has_text="2-step login for email")
    mfa.get_by_role("button", name=re.compile("^Mark done")).click()
    expect(page.locator("#action-message")).to_contain_text("Done: Turn on 2-step login")
    expect(page.locator("#action-done")).to_contain_text("2-step login for email")
    expect(rows).to_have_count(count - 1)
    open_module(page, "habits")
    expect(page.locator("#habits-list li[data-key=mfa] button[data-answer=yes]")).to_have_attribute("aria-pressed", "true")
    open_module(page, "actions")
    page.get_by_role("button", name=re.compile("^Undo: Turn on 2-step login")).click()
    expect(rows).to_have_count(count)


def test_browser_v2_security_habits_score_and_rupees(server, page):
    """V2-P2: plain yes/no questions, a score out of 100 and the ₹ each yes saves; answers save at once and
    are the same protections the expert view shows."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "habits")
    expect(page.locator("#habits-score")).to_have_text("0 / 100")
    expect(page.locator("#habits-list > li")).to_have_count(16)   # FIX-M2: + 2 payment-safety questions
    mfa = page.locator("#habits-list li[data-key=mfa]")
    expect(mfa).to_contain_text("saves about ₹")
    mfa.get_by_role("button", name="Yes").click()   # UI-W2: Yes / No / Not sure buttons
    expect(page.locator("#habits-score")).to_have_text("6 / 100")
    expect(page.locator("#habits-list li[data-key=mfa]")).to_contain_text("This saves you about ₹")
    page.locator("#habits-list li[data-key=logs]").get_by_role("button", name="Yes").click()
    expect(page.locator("#habits-score")).to_have_text("12 / 100")
    expect(page.locator("#habits-list li[data-key=logs]")).to_contain_text("counts for your score")
    expect(page.locator("#habits-saved")).to_contain_text("save you about ₹")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P2-security-habits.png"), full_page=True)
    open_module(page, "protections")   # the expert view shows the same answer
    expect(page.locator("#controls-list li[data-key=mfa] input[type=checkbox]")).to_be_checked()


def test_browser_v2_alerts_in_plain_words_with_details(server, page):
    """V2-P3: only this organisation's alerts, in plain words with what to do; the CVE ID only under Details;
    the e-mail / Telegram channels are set up on the same page (unchanged S8-T2 buttons)."""
    from app.services import alerts
    alerts.run_kev_alerts({"CVE-2014-0160": "2022-05-04"})   # baseline
    alerts.run_kev_alerts({"CVE-2014-0160": "2022-05-04", "CVE-2021-44228": "2026-11-29"})
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "alerts")
    item = page.locator("#plain-alert-list > li")
    expect(item).to_have_count(1)
    expect(item).to_contain_text("Attackers have started using a known weakness in Apache Log4j 2.14.1")
    expect(item).to_contain_text("What to do: Update Apache Log4j 2.14.1 today")
    expect(item.get_by_text("CVE-2021-44228", exact=False)).to_be_hidden()
    item.locator("summary").click()
    expect(item.get_by_text("CVE-2021-44228", exact=False)).to_be_visible()
    expect(page.locator("#plain-alert-channels")).to_be_hidden()   # FIX-M3: this CRQ can't send e-mail / Telegram
    expect(page.locator("#nav-alert-badge")).to_have_text("1")       # a new alert: a number in the menu
    open_module(page, "alerts")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P3-alerts.png"), full_page=True)
    open_module(page, "home")
    expect(page.locator("#dash-recent")).to_contain_text("Attackers have started using")


def test_browser_v2_reports_progress_compliance_and_one_page_summary(server, page):
    """V2-P3: save today's check → progress; habits move the readiness bars (with the honest disclaimer);
    the 1-page owner summary prints to ONE A4 page."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "alerts")   # UI-W1: Alerts & Reports
    expect(page.locator("#progress-rows")).to_contain_text("No saved checks yet")
    page.locator("#progress-save").click()
    expect(page.locator("#progress-message")).to_contain_text("Today's check is saved")
    expect(page.locator("#progress-rows tr")).to_have_count(1)
    expect(page.locator("#compliance-list > li")).to_have_count(3)
    expect(page.locator("#compliance-list li[data-key=certin]")).to_contain_text("0% · Early stage")
    expect(page.locator("#compliance-disclaimer")).to_contain_text("not a certification")
    open_module(page, "habits")
    for key in ("report_6h", "logs", "incident_plan"):
        page.locator(f"#habits-list li[data-key={key}]").get_by_role("button", name="Yes").click()
        expect(page.locator(f"#habits-list li[data-key={key}] button[data-answer=yes]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#habits-score")).to_have_text("19 / 100")   # all three answers saved
    open_module(page, "alerts")
    expect(page.locator("#compliance-list li[data-key=certin]")).to_contain_text("50% · Partly ready")
    page.locator("#progress-save").click()
    expect(page.locator("#progress-rows tr")).to_have_count(2)
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.locator("#compliance-list details").first.locator("summary").click()
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P3-reports-compliance.png"), full_page=True)
    page.locator("#owner-summary-link").click()
    page.wait_for_url(server + "/summary")
    for heading in ("Am I safe?", "Do these first", "Progress over time", "Compliance readiness"):
        expect(page.locator("h2", has_text=heading)).to_be_visible()
    expect(page.locator("body")).not_to_contain_text("P95")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P3-owner-summary.png"), full_page=True)
    page.emulate_media(media="print")
    expect(page.locator("#print")).to_be_hidden()
    pdf = page.pdf(format="A4", print_background=True)
    assert pdf.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page[^s]", pdf)) == 1   # one page
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        with open(os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P3-owner-summary.pdf"), "wb") as out:
            out.write(pdf)


def test_browser_v2_advanced_view_is_off_by_default_and_reveals_the_expert_cards(server, page):
    """V2-P4: a new customer sees only the 7 customer modules; the expert modules (maths, CVE lists, loss curve,
    tornado, glossary) appear only after switching the Advanced view on in Settings, which this browser remembers."""
    expect = playwright_api.expect
    page.goto(server)
    for name in CUSTOMER_MODULES:
        expect(page.locator(f"#modules-nav a[data-module-link={name}]")).to_be_visible()
    for name in EXPERT_MODULES:
        expect(page.locator(f"#modules-nav a[data-module-link={name}]")).to_be_hidden()
    expect(page.locator("#glossary-link")).to_have_count(0)   # FIX-M3: the header keeps only Log out
    expect(page.locator("#report-link")).to_have_count(0)
    page.goto(server + "/#money")   # an expert address while the Advanced view is off
    expect(page.locator("#mod-settings")).to_be_visible()
    expect(page.locator("#advanced-note")).to_contain_text('"Money at risk" is part of the Advanced view')
    open_module(page, "alerts")
    expect(page.locator("#kev-alerts")).to_be_hidden()
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        open_module(page, "settings")
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P4-settings.png"), full_page=True)
    open_module(page, "settings")
    page.locator("#advanced-toggle").check()
    expect(page.locator("#advanced-note")).to_be_hidden()
    for name in EXPERT_MODULES:
        expect(page.locator(f"#modules-nav a[data-module-link={name}]")).to_be_visible()
    page.reload()   # remembered in this browser
    expect(page.locator("#modules-nav a[data-module-link=money]")).to_be_visible()
    page.click("#modules-nav a[data-module-link=money]")
    expect(page.locator("#kpi-p95")).to_contain_text("₹")   # the maths is back
    expect(page.locator("#curve")).to_be_visible()
    page.click("#modules-nav a[data-module-link=alerts]")
    expect(page.locator("#kev-alerts")).to_be_visible()
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "V2-P4-advanced-on.png"))
    page.click("#modules-nav a[data-module-link=settings]")
    page.locator("#advanced-toggle").uncheck()
    expect(page.locator("#modules-nav a[data-module-link=money]")).to_be_hidden()


def test_browser_v2_settings_change_password_button(server, page):
    """V2-P4: change your own password from Settings (POST /api/auth/password); a wrong current password or two
    different new ones are refused in plain words; the new password works at the next log-in."""
    expect = playwright_api.expect
    page.goto(server)
    open_module(page, "settings")
    page.locator("#password-open").click()   # UI-W2: the form is in a dialog
    form = page.locator("#password-form")
    form.locator("[name=current]").fill(BROWSER_PASSWORD)
    form.locator("[name=new]").fill("a brand new password")
    form.locator("[name=again]").fill("a different password")
    form.get_by_role("button", name="Change password").click()
    expect(page.locator("#password-message")).to_have_text("The two new passwords are not the same.")
    form.locator("[name=current]").fill("not my password")
    form.locator("[name=again]").fill("a brand new password")
    form.get_by_role("button", name="Change password").click()
    expect(page.locator("#password-message")).to_contain_text("the current password is wrong")
    form.locator("[name=current]").fill(BROWSER_PASSWORD)
    form.get_by_role("button", name="Change password").click()
    expect(page.locator("#password-message")).to_contain_text("Password changed")
    page.locator("#password-close").click()
    expect(page.locator("#security")).to_be_visible()   # 2FA, alert channels, team and downloads are here too
    expect(page.locator("#alert-channels-card")).to_be_hidden()   # FIX-M3: shown only when CRQ can send
    expect(page.locator("#people")).to_be_visible()
    expect(page.locator("#export-card a[href='/api/export/inventory.csv']")).to_be_visible()
    page.click("#logout")
    page.wait_for_url(server + "/login")
    page.fill("[name=email]", BROWSER_EMAIL)
    page.fill("[name=password]", "a brand new password")
    page.click("#login-button")
    page.wait_for_url(server + "/")
