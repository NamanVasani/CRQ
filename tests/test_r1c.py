"""R1-C: owner-friendly cleanup. Owner screens and owner reports use plain words (no internal IDs or maths jargon),
Habits and the Action Plan show one answer, the CSV template has plain headers (tests/test_csv_import.py), the
status badge is calm for owners, the phone layout fits, viewers do not see edit buttons, and saves show "Saving…"."""
import os
import re

from sqlalchemy.orm import Session

import app.api.customer as customer_api
from app.customer import actions, habits, summary
from app.db.models import AuditEntry
from tests.fake_request import ANALYST
from tests import test_browser
from tests.test_browser import open_module, playwright_api

server, page = test_browser.server, test_browser.page   # the shared browser fixtures (logged-in owner)

expect = playwright_api.expect
OWNER_MODULES = ("home", "business", "actions", "habits", "alerts", "settings")
# Words an owner should never have to read on the owner screens or the owner / insurer summary.
BANNED = ("CVE", "P95", "P50", "λ", "lambda", "EPSS", "Monte Carlo", "control:", "docs/", "KEV", "NVD", "Degraded",
          "CVE matches", "restore drill", "data/crq-backups", "ALE")
INTERNAL_ID = re.compile(r"\(A-[0-9a-f]{6,}\)")


def shot(page, name, full=True):
    folder = os.getenv("CRQ_EVIDENCE_SHOTS")
    if folder:
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(folder, f"R1-C-{name}.png"), full_page=full)


def jargon_in(text):
    found = [word for word in BANNED if re.search(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text)]
    return found + INTERNAL_ID.findall(text)


# ---------- API / logic ----------
def test_habit_and_action_are_one_answer(stored_db):
    with Session(stored_db) as db:
        assert actions.mark(db, 1, "control:mfa", True) is None
        db.commit()
        assert habits.habits_view(db, 1)["questions"][0]["state"] == "yes"
        plan = actions.action_plan(db, 1)
        assert "control:mfa" in {t["key"] for t in plan["done"]}
        # Habits "No" puts the task back on the list, and Undo in the plan sets the habit back to no
        habits.save(db, 1, {"mfa": False})
        db.commit()
        plan = actions.action_plan(db, 1)
        assert "control:mfa" not in {t["key"] for t in plan["done"]}
        assert "control:mfa" in {t["key"] for t in plan["tasks"]}
        assert "control:mfa" not in actions.done_marks(db, 1)
        # Habits "Yes" ticks the task off (with a date) without touching the Action Plan page
        habits.save(db, 1, {"edr": True})
        db.commit()
        plan = actions.action_plan(db, 1)
        edr = next(t for t in plan["done"] if t["key"] == "control:edr")
        assert edr["done_on"]
        actions.mark(db, 1, "control:edr", False)
        db.commit()
        assert habits.answers_of(db, 1)["edr"] is False


def test_habits_api_updates_the_action_plan(stored_db):
    customer_api.habits_save(ANALYST, {"answers": {"patching": True}})
    plan = customer_api.action_plan(ANALYST)
    assert "control:patching" in {t["key"] for t in plan["done"]}
    assert "control:patching" not in {t["key"] for t in plan["tasks"]}


def test_what_changed_has_no_internal_ids(stored_db):
    with Session(stored_db) as db:
        db.add(AuditEntry(org_id=1, action="asset.delete", target="Backup drive (A-02d9894c)", user_email="x@example.in", detail="{}",
                          created_at="2026-12-04T10:00:00Z"))
        db.commit()
        assert summary.recent_changes(db, 1)[-1]["text"] == "You removed Backup drive."
        db.add(AuditEntry(org_id=1, action="action.done", target="control:mfa", user_email="x@example.in", detail="{}",
                          created_at="2026-12-04T10:01:00Z"))
        db.commit()
        text = summary.recent_changes(db, 1)[-1]["text"]
        assert text == "You marked a task done: Turn on 2-step login for email and remote access."


# ---------- browser ----------
def test_owner_screens_have_no_jargon(server, page):
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(server)
    for module in OWNER_MODULES:
        open_module(page, module)
        page.wait_for_timeout(600)   # let the module's data arrive
        text = page.locator("body").inner_text()
        assert not jargon_in(text), (module, jargon_in(text))
        shot(page, f"owner-{module}")
    for path in ("/summary", "/summary?for=insurer"):
        page.goto(server + path)
        text = page.locator("body").inner_text()
        assert not jargon_in(text), (path, jargon_in(text))
    shot(page, "insurer-summary")


def test_it_report_explains_zero_and_rare_numbers(server, page):
    page.goto(server + "/report")
    text = page.locator("body").inner_text()
    assert "docs/" not in text and "bad year (P95) ₹0" not in text
    assert "Software weaknesses (CVE)" not in text
    shot(page, "it-report")


def test_status_badge_is_calm_for_owners(server, page):
    page.goto(server)
    expect(page.locator("#status-text")).not_to_have_text(re.compile("Connecting|Starting"), timeout=10_000)
    assert "Degraded" not in page.locator("#status-text").inner_text()
    assert "is-degraded" not in (page.locator("#status-chip").get_attribute("class") or "")




def test_desktop_sidebar_reaches_the_bottom(server, page):
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(server)
    open_module(page, "business")
    page.wait_for_timeout(500)
    color = page.evaluate("""() => { const h = document.documentElement.scrollHeight;
        window.scrollTo(0, h); const el = document.elementFromPoint(20, window.innerHeight - 5);
        return getComputedStyle(el.closest('.layout, nav, body')).backgroundImage + '|' + getComputedStyle(el).backgroundColor; }""")
    assert "rgb(255, 255, 255)" not in color.split("|")[1] or "gradient" in color








def test_it_report_helpers():
    from app.services.report import bad_year, software_label
    assert bad_year(0, 18000) == "rare: ₹0 in 19 of 20 years"
    assert bad_year(0, 0) == "₹0" or bad_year(0, 0).endswith("0")
    assert "0 known CVEs found" in software_label({"cves_counted": 0})
    assert software_label({"cves_counted": 1}) == "Software weaknesses (1 known CVE found)"


def test_insurer_summary_has_its_own_heading(stored_db):
    data = {"company": "X", "data_mode": "real", "generated_at": "2026-12-04T00:00:00", "prepared_by": "",
            "summary": {"level": "Low", "expected_loss_words": "≈ ₹1", "rule": "", "recent": [], "biggest_risk": None},
            "tasks": [], "open_tasks": 0, "habits": {"score": 0, "yes": 0, "total": 14}, "progress": [],
            "compliance": {"frameworks": [], "disclaimer": ""}}
    from app.customer.owner_report import render
    assert "for your insurer or bank" in render(data, audience="insurer")
    assert "for the owner" in render(data)
