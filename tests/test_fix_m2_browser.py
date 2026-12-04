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
    page.goto(server + "/#home")
    expect(page.locator("#dash-empty")).to_be_visible()
    expect(page.locator("#dash-empty")).to_contain_text("Add your systems to see your risk")
    expect(page.locator("#dash-full")).to_be_hidden()
    page.locator("#dash-empty a", has_text="Add your systems").click()
    expect(page).to_have_url(re.compile("#business$"))


@pytest.mark.parametrize("who,urgent,specific", [
    ("A", "Upgrade Windows 10 on Staff computers", "Lock down AnyDesk remote access"),
    ("B", "Upgrade FortiOS 7.0.12 on Office firewall / VPN", "Turn on two-step verification in WhatsApp Business")])
@pytest.mark.parametrize("width", [1280, 390])
def test_owner_flow(server, browser_page, who, urgent, specific, width):  # noqa: F811
    page = browser_page
    page.set_viewport_size({"width": width, "height": 900})
    sign_up(page, server, who)
    page.goto(server + "/#home")
    expect(page.locator("#dash-full")).to_be_visible()
    expect(page.locator("#dash-empty")).to_be_hidden()
    expect(page.locator("#dash-quick-name")).to_contain_text(urgent)   # Do this first = the plan's first task
    biggest = page.locator("#dash-biggest-name").inner_text()
    expect(page.locator("#dash-systems li").first).to_contain_text(biggest)   # Biggest risk = first bar
    loss = page.locator("#dash-likely").inner_text()   # "≈ ₹4.6 lakh a year"
    score = page.locator("#dash-habits").inner_text()

    page.goto(server + "/#actions")
    expect(page.locator("#action-risk-now")).to_have_text(loss.replace("≈ ", "").replace(" a year", "/yr"))
    cards = page.locator("#action-rows .task-card")
    expect(cards.first).to_contain_text(urgent)
    expect(cards.first.locator(".tag-urgent")).to_be_visible()
    card = cards.filter(has_text=specific)
    card.get_by_role("button", name="How to do it").click()
    expect(card.locator(".task-steps li").first).to_be_visible()
    assert 3 <= card.locator(".task-steps li").count() <= 6
    cards.first.get_by_role("button", name=re.compile("^Mark done")).click()
    expect(page.locator("#action-message")).to_contain_text("✓ Done: " + urgent)
    expect(page.locator("#action-done")).to_contain_text(urgent)
    pay = cards.filter(has_text="Phone to confirm before paying")
    pay.get_by_role("button", name=re.compile("^Mark done")).click()
    expect(page.locator("#action-message")).to_contain_text("Security Habits now says \"Yes\"")

    page.goto(server + "/#habits")
    row = page.locator('#habits-list li[data-key="pay_verify"]')
    expect(row.locator('button[data-answer="yes"]')).to_have_attribute("aria-pressed", "true")
    assert page.locator("#habits-score").inner_text() != f"{score} / 100"   # the yes counted
    unanswered = page.locator('#habits-list li[data-key="pay_dual"]')
    expect(unanswered).to_contain_text("Not answered yet")
    expect(unanswered.locator("button[aria-pressed=true]")).to_have_count(0)
    for answer in ("no", "unsure", "yes"):
        unanswered.locator(f'button[data-answer="{answer}"]').click()
        expect(unanswered.locator(".habit-saved")).to_contain_text("✓ Saved")
        expect(unanswered.locator(f'button[data-answer="{answer}"]')).to_have_attribute("aria-pressed", "true")
    final = page.locator("#habits-score").inner_text()
    page.goto(server + "/#home")
    expect(page.locator("#dash-habits")).to_have_text(final.split(" /")[0])
    if width == 390:
        assert page.evaluate("document.documentElement.scrollWidth") <= 392   # no sideways scrolling on a phone
