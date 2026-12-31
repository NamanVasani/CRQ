"""Four gaps fixed together (Dec 2026, "fix/safe-version-eye-signup").

1. The task title names the LOWEST version with no known weakness at all (not just the ones in the current version),
   checked with the same matcher as the Mark-done pop-up, so the title's version is exactly what the pop-up accepts.
2. The version picker lists every newer fix version from the weakness data, and the catalogue has newer real releases.
3. Every password box has an eye button (show / hide), no inline script.
4. Sign-up reads CRQ_SIGNUP from .env too (the app does not load .env into the environment); the public demo never
   allows sign-up.
"""
import json
import os
import re
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.auth import accounts, ratelimit
from app.customer import actions
from app.main import app
from scripts.build_catalog_versions import MAX_FETCHED, sort_newest_first
from tests.asgi_client import Client
from tests.test_fix_m2 import sign_up
from tests.test_mark_done_version import add_system, confirm, load_ranges, plan, task_of

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "app" / "web"
# CVE-1 is in 2.4.25 and fixed in 2.4.69; CVE-2 only came in 2.4.66 and is fixed in 2.4.71, so 2.4.69 is NOT safe
RANGES = [   # (CVE, exact, start, start incl., end, end incl., attacked now)
    ("CVE-2025-00001", None, None, True, "2.4.69", False, False),
    ("CVE-2025-00002", None, "2.4.66", True, "2.4.71", False, False),
]


@pytest.fixture
def client(empty_db):
    actions._plans.clear()
    return Client(app)


def apache_shop(client, engine, version="2.4.25", ranges=RANGES):
    sign_up(client, "A", with_systems=False)
    add_system(client, "Chamilo", "Apache", "HTTP Server", version)
    load_ranges(engine, ranges)


# ---------- 1. the title's safe version ----------
def test_apache_2_4_25_title_names_2_4_71_not_2_4_69(client, empty_db):
    apache_shop(client, empty_db)
    task = task_of(client, "update:")
    assert task["task"] == "Update HTTP Server 2.4.25 on Chamilo to 2.4.71 or newer"
    assert task["target_version"] == "2.4.71 or newer"
    assert any("2.4.71 or newer" in step for step in task["steps"])


def test_title_target_is_exactly_what_the_mark_done_popup_accepts(client, empty_db):
    apache_shop(client, empty_db)
    task = task_of(client, "update:")
    refused = confirm(client, task["key"], "2.4.69")
    assert refused.status == 409 and refused.json()["code"] == "still_at_risk"
    assert refused.json()["target"] == task["target_version"]   # the pop-up names the same version as the title
    assert "Update to 2.4.71 or newer" in refused.json()["errors"][0]
    accepted = confirm(client, task["key"], task["target_version"].split()[0])
    assert accepted.status == 200 and accepted.json()["safe"]


def test_no_known_safe_version_says_the_latest_version_from_the_maker(client, empty_db):
    every = [("CVE-2025-00003", None, "2.4.0", True, None, False, False)]   # no fixed version known
    apache_shop(client, empty_db, ranges=every)
    task = task_of(client, "update:")
    assert task["task"].endswith("to the latest version from the maker")
    assert task["target_version"] is None and "or newer" not in task["task"]


def test_including_end_without_a_known_next_release_is_honest(client, empty_db, monkeypatch):
    from app.inventory import catalogue
    monkeypatch.setattr(catalogue, "release_versions", lambda *a, **k: [])
    upto = [("CVE-2025-00004", None, None, True, "2.4.99", True, False)]   # "up to 2.4.99 (including)"
    apache_shop(client, empty_db, ranges=upto)
    assert task_of(client, "update:")["task"].endswith("to the latest version from the maker")


# ---------- 2. the picker and the catalogue ----------
def test_every_task_safe_version_is_in_its_picker(client, empty_db):
    apache_shop(client, empty_db)
    add_system(client, "Old web", "Apache", "HTTP Server", "2.4.49")
    load_ranges(empty_db, RANGES + [("CVE-2021-41773", "2.4.49", None, True, None, False, True)])
    tasks = [t for t in plan(client)["tasks"] if t["key"].startswith("update:")]
    assert len(tasks) == 2
    for task in tasks:
        pick = task["pick"]
        listed = client.get(f"/api/inventory/catalogue/{pick['entry_id']}/versions?newer_than={pick['current']}"
                            ).json()["versions"]
        assert task["target_version"].split()[0] in listed, (task["task"], listed[:10])


def test_picker_lists_newer_fix_versions_newest_first(client, empty_db):
    apache_shop(client, empty_db)
    listed = client.get("/api/inventory/catalogue/apache-apache-http-server/versions").json()["versions"]
    assert listed[:3] == ["2.4.72", "2.4.71", "2.4.70"]   # real releases from the official change log


def test_catalogue_has_current_real_releases_from_the_fetched_file():
    products = {(p["vendor"], p["product"]): p["versions"]
                for p in json.loads((WEB / "static" / "catalog" / "software-catalog.json").read_text())["products"]}
    fetched = json.loads((ROOT / "scripts" / "catalog_releases.json").read_text())
    assert set(fetched["sources"]) == set(fetched["versions"])
    for key, versions in fetched["versions"].items():
        vendor, product = key.split("|", 1)
        assert set(sort_newest_first(versions)[:MAX_FETCHED]) <= set(products[(vendor, product)]), key
    apache = products[("Apache", "Apache HTTP Server")]
    assert {"2.4.64", "2.4.69", "2.4.71", "2.4.72"} <= set(apache) and apache[0] == "2.4.72"
    assert products[("F5", "nginx")][0] != "1.28" and products[("PHP Group", "PHP")][0] != "8.4"


# ---------- 3. the eye button ----------
def test_eye_script_on_every_page_with_a_password_and_no_inline_script():
    for page in ("login.html", "index.html"):
        html = (WEB / page).read_text()
        assert 'type="password"' in html and '<script src="/static/js/password-eye.js" defer></script>' in html
        assert not re.search(r"\son[a-z]+=", html) and not re.search(r"<script>(?!\s*</script>)", html)
    js = (WEB / "static" / "js" / "password-eye.js").read_text()
    for words in ("button.type = 'button'", "'Show password'", "'Hide password'", "aria-pressed",
                  "setSelectionRange", "input[type=\"password\"]"):
        assert words in js
    css = (WEB / "static" / "css" / "crq.css").read_text()
    assert ".pw-eye" in css and "-webkit-credentials-auto-fill-button" in css


# ---------- 4. sign-up from .env ----------
def write_env(text):
    Path(os.environ["CRQ_ENV_FILE"]).write_text(text)


def test_signup_closed_by_default_once_an_account_exists(client, empty_db):
    sign_up(client, "A", with_systems=False)   # the very first account may always sign up
    with Session(empty_db) as db:
        assert accounts.signup_open(db) is False


@pytest.mark.parametrize("where", ["environment", ".env file"])
def test_signup_open_from_environment_or_env_file(client, empty_db, monkeypatch, where):
    sign_up(client, "A", with_systems=False)
    if where == "environment":
        monkeypatch.setenv("CRQ_SIGNUP", "open")
    else:
        write_env("NVD_API_KEY=not-a-real-key\nCRQ_SIGNUP=open\n")
    with Session(empty_db) as db:
        assert accounts.signup_open(db) is True
    assert Client(app).get("/api/auth/status").json()["signup_open"] is True


@pytest.mark.parametrize("where", ["environment", ".env file"])
def test_public_demo_never_allows_signup(client, empty_db, monkeypatch, where):
    write_env("CRQ_SIGNUP=open\n" + ("CRQ_PUBLIC_DEMO=on\n" if where == ".env file" else ""))
    if where == "environment":
        monkeypatch.setenv("CRQ_PUBLIC_DEMO", "on")
    with Session(empty_db) as db:
        assert accounts.signup_open(db) is False


def test_signup_end_to_end_new_business_sees_only_its_own_empty_org(client, empty_db):
    write_env("CRQ_SIGNUP=open\n")
    apache_shop(client, empty_db)   # business A with a system
    login = (WEB / "login.html").read_text()
    assert 'New here? <button type="button" class="linkish" id="signup-open">Create account</button>' in login
    other = Client(app)
    short = other.post("/api/auth/signup", json={"email": "b@example.in", "password": "short"})
    assert short.status == 422 and "10" in " ".join(short.json()["errors"])
    made = other.post("/api/auth/signup", json={"email": "b@example.in", "password": "a long enough password",
                                                "business_name": "Shah Traders"})
    assert made.status == 201, made.body
    assert not other.get("/api/inventory/software").json()["rows"]
    assert not [t for t in other.get("/api/v2/actions").json()["tasks"] if t["key"].startswith("update:")]


def test_signup_has_the_rate_limit(client, empty_db):
    write_env("CRQ_SIGNUP=open\n")
    ratelimit.reset_all()
    answers = [Client(app).post("/api/auth/signup", json={"email": f"p{n}@example.in", "password": "short"}).status
               for n in range(ratelimit.SIGNUPS_PER_IP + 1)]
    assert answers[-1] == 429
