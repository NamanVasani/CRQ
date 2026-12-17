"""CERT-In in the real browser: the "Act today" alert and the small CERT-In tag on My Business (with the official link)."""
import json
from datetime import date, datetime, timezone

import pytest
from sqlalchemy.orm import Session

from app.db.models import Asset, Software
from app.intel import certin
from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)
from tests.test_certin import CISCO_CVE, parsed

playwright_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
expect = playwright_api.expect


def seed(engine):
    with Session(engine) as db:
        db.add(Asset(id="MAIL-GW", name="Mail gateway", asset_type="server", criticality_tier="high", internet_facing=True,
                     org_id=1, software=[Software(vendor="Cisco", product="Cisco Secure Email Gateway", version="3.13.2",
                                                  known_cves=json.dumps([CISCO_CVE]))]))
        certin.store_note(db, {**parsed("CIVN-2026-0612"), "date": date.today().isoformat()}, datetime.now(timezone.utc))
        db.commit()
        certin.create_alerts(db)
        db.commit()


@pytest.mark.parametrize("width", [1440, 390])
def test_certin_alert_and_my_business_tag(stored_db, server, page, width):  # noqa: F811
    errors = []
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda problem: errors.append(str(problem)))
    seed(stored_db)
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{server}/#alerts")
    page.locator("#page-alerts .tab[data-tab=today]").click()
    card = page.locator("#al-list .alert-card.alert-certin")
    expect(card).to_have_count(1)
    expect(card.locator(".alert-title")).to_have_text(
        "🇮🇳 CERT-In warning (CRITICAL): Mail gateway — Remote Code Injection Vulnerability in Cisco Secure Email Gateway. "
        "Apply the vendor's security update.")
    expect(card.locator(".pill")).to_have_text("Act today")
    link = card.locator("a", has_text="Official CERT-In note CIVN-2026-0612")
    assert link.get_attribute("href").endswith("VLCODE=CIVN-2026-0612")
    page.goto(f"{server}/#business")
    row = page.locator("#mb-csv-rows tr.mb-row", has_text="Mail gateway")
    expect(row.locator(".certin-tag")).to_have_text("CERT-In")
    row.locator(".mb-check").click()
    details = page.locator("#mb-csv-rows tr.row-details:visible .certin-line")
    expect(details).to_contain_text("CERT-In CRITICAL")
    expect(details).to_contain_text("Remote Code Injection Vulnerability in Cisco Secure Email Gateway")
    assert details.locator("a").get_attribute("href").endswith("VLCODE=CIVN-2026-0612")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    assert errors == [], errors
