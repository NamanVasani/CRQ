"""User test 2, items 6 and 23: Enter in "Create your account" creates the account (also from an invite link), and pressing the
button twice never ends in an error 500."""
import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import accounts, orgs
from app.db.models import Org, User
from tests.test_browser import page, server  # noqa: F401  (pytest fixtures)

expect = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed").expect
PASSWORD = "a long enough password"


def log_out(page, server):  # noqa: F811
    page.context.clear_cookies()
    page.goto(server + "/login")


@pytest.mark.parametrize("field", ["email", "password", "business_name"])
def test_enter_in_the_signup_form_creates_the_account(server, page, stored_db, monkeypatch, field):  # noqa: F811
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    log_out(page, server)
    page.click("#signup-open")
    page.fill("[name=email]", "new.owner@shop.example.in")
    page.fill("[name=password]", PASSWORD)
    page.fill("[name=business_name]", "Mehta Medical")
    page.press(f"[name={field}]", "Enter")
    page.wait_for_url(server + "/")
    with Session(stored_db) as db:
        assert db.scalar(select(func.count()).select_from(Org).where(Org.name == "Mehta Medical")) == 1


def test_enter_without_a_business_name_says_what_is_missing(server, page, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    log_out(page, server)
    page.click("#signup-open")
    page.fill("[name=email]", "new.owner@shop.example.in")
    page.fill("[name=password]", PASSWORD)
    page.press("[name=password]", "Enter")
    expect(page.locator("#login-message")).to_have_text("Type your business name to create an account.")


def test_enter_in_the_invite_form_joins_the_business(server, page, stored_db):  # noqa: F811
    with Session(stored_db) as db:
        owner = db.scalar(select(User.id))
        code, _, _ = orgs.create_invite(db, 1, "viewer", owner)
    page.context.clear_cookies()
    page.goto(f"{server}/login?invite={code}")
    page.fill("[name=email]", "staff@shop.example.in")
    page.fill("[name=password]", PASSWORD)
    page.press("[name=password]", "Enter")
    page.wait_for_url(server + "/")
    with Session(stored_db) as db:
        new = db.scalar(select(User.id).where(User.email == "staff@shop.example.in"))
        assert orgs.role_of(db, new, 1) == "viewer"


def test_enter_still_signs_in_after_switching_back(server, page):  # noqa: F811
    from tests.test_browser import BROWSER_EMAIL, BROWSER_PASSWORD
    page.context.clear_cookies()
    page.goto(server + "/login")
    page.evaluate("document.querySelector('#signup-open').click(); document.querySelector('#login-open').click()")
    page.fill("[name=email]", BROWSER_EMAIL)
    page.fill("[name=password]", BROWSER_PASSWORD)
    page.press("[name=password]", "Enter")
    page.wait_for_url(server + "/")


def test_double_click_on_create_account_asks_once(server, page, stored_db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CRQ_SIGNUP", "open")
    log_out(page, server)
    asked = []
    page.on("request", lambda request: asked.append(request.url) if request.url.endswith("/signup") else None)
    page.click("#signup-open")
    page.fill("[name=email]", "twice@shop.example.in")
    page.fill("[name=password]", PASSWORD)
    page.fill("[name=business_name]", "Twice Stores")
    page.dblclick("#signup-button")
    page.wait_for_url(server + "/")
    assert len(asked) == 1


def test_two_signups_at_the_same_moment_never_crash(stored_db, monkeypatch):
    """The same address twice at once (two tabs, a slow phone): one account, and a plain sentence for the other."""
    gate, results = threading.Barrier(2), []
    real = accounts.hasher.hash

    class Slow:
        @staticmethod
        def hash(password):   # both requests have already seen "this address is free"
            gate.wait(timeout=10)
            return real(password)
    monkeypatch.setattr(accounts, "hasher", Slow)

    def create():
        with Session(stored_db) as db:
            try:
                user, errors = accounts.create_user(db, "race@shop.example.in", PASSWORD)
                results.append(("made" if user else "refused", errors))
            except Exception as problem:   # noqa: BLE001
                results.append(("crashed", repr(problem)))
    threads = [threading.Thread(target=create) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [("made", []), ("refused", [accounts.EMAIL_TAKEN])]
