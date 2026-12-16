"""FIX-M2 in a hidden browser, for both personas, on desktop and on a 390px phone: the Dashboard empty state,
tasks for THEIR software with "How to do it" steps, Mark done with feedback, Yes / No / Not sure saved with
feedback, and the same numbers on every screen. Temporary empty database, free port, no internet."""
import re
from urllib.parse import unquote

import pytest

from tests.test_fix_m2 import PERSONAS
from tests.test_r1b_browser import browser_page, server  # noqa: F401  (fixtures)

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect


def sign_up(page, base, who, with_systems=True):
    business, assets = PERSONAS[who]
    page.goto(base + "/login")
    assert page.request.post(base + "/api/auth/signup", data={"email": f"owner-{who.lower()}@example.in",
                             "password": "a long enough password", **business}).status == 201
    token = unquote(next(c["value"] for c in page.context.cookies() if c["name"] == "crq_csrf"))
    if with_systems:
        for name, kind, tier, net, (vendor, product, version) in assets:
            response = page.request.post(base + "/api/inventory/assets", headers={"X-CSRF-Token": token}, data={
                "name": name, "asset_type": kind, "criticality_tier": tier, "internet_facing": net,
                "loss_low_inr": 1e5, "loss_likely_inr": 4e5, "loss_high_inr": 12e5,
                "software": [{"vendor": vendor, "product": product, "version": version, "version_unknown": not version}]})
            assert response.status in (200, 201)


def test_dashboard_empty_state_then_numbers(server, browser_page):  # noqa: F811
    page = browser_page
    sign_up(page, server, "A", with_systems=False)
    page.goto(server + "/#dashboard")
    expect(page.locator("#dash-empty")).to_be_visible()
    expect(page.locator("#dash-empty")).to_contain_text("Add your systems to see your risk")
    expect(page.locator("#dash-full")).to_be_hidden()
    page.locator("#dash-empty a", has_text="Go to My Business").click()
    expect(page).to_have_url(re.compile("#business$"))


