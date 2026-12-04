"""R1-A in the browser: My Business shows truthful statuses (never "Up to date" for software CRQ didn't check).
The browser fixtures (server, page) come from tests/test_browser.py."""
# ruff: noqa: F811
import os
import re

from sqlalchemy.orm import Session

from tests.test_browser import open_module, page, playwright_api, server  # noqa: F401 (fixtures)
from tests.test_r1a_statuses import add, save_feed_copies

expect = playwright_api.expect


def test_r1a_my_business_badges(stored_db, server, page):
    save_feed_copies()
    with Session(stored_db) as db:
        add(db, "Reception PC", "Windows 10", "22H2")
        add(db, "Clinic firewall", "FortiOS", "7.0.12", vendor="Fortinet")
        add(db, "Hospital system", "CityCare HMS (custom)", "2.3")
        add(db, "Office website", "WordPress")
        add(db, "Staff mail", "Microsoft 365")
        add(db, "Accounts PC", "Tally Prime", "5.0")
        add(db, "Backup firewall", "FortiGate", "7.4.5")
        from app.services.assessment import recalculate_risk
        recalculate_risk(db)
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(server)
    open_module(page, "business")

    def badge(name):
        return page.locator("#biz-rows tr", has_text=name).locator(".status")
    expect(badge("Reception PC")).to_have_text("Out of support")
    expect(badge("Clinic firewall")).to_have_text("Out of support · 1 problem found · 1 actively exploited")
    expect(badge("Hospital system")).to_have_text("Can't check automatically")
    expect(page.locator("#biz-rows tr", has_text="Hospital system")).to_contain_text("security-update policy")
    expect(badge("Office website")).to_have_text("Version needed to check")
    expect(badge("Staff mail")).to_have_text("Managed by provider")
    expect(badge("Accounts PC")).to_have_text("Can't check automatically")
    expect(badge("Backup firewall")).to_have_text("Checked – no known problems")
    expect(page.locator("#biz-rows")).not_to_contain_text("Up to date")
    if os.getenv("CRQ_EVIDENCE_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CRQ_EVIDENCE_SHOTS"], "r1a-business-statuses.png"), full_page=True)
    # only checked rows are green; everything not truly checked is never green
    for row in page.locator("#biz-rows tr").all():
        status = row.locator(".status")
        if "is-good" in (status.get_attribute("class") or ""):
            expect(status).to_have_text(re.compile("^Checked"))
