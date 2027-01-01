"""R1-A: truthful software statuses on My Business. CRQ never says a program is fine unless it really
checked it: recognised product + NVD name + affected-version data + a version, and nothing matched."""
import json
from datetime import date
from types import SimpleNamespace

from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy.orm import Session

from app.config import ROOT
from app.inventory import editing
from app.intel import adapters, eol, lookup
from app.intel.names import match
from app.intel.software_status import link_status
from app.services.assessment import recalculate_risk
from tests.other_names import load_other_names

FORTIOS = "cpe:2.3:o:fortinet:fortios"
FIXTURES = ROOT / "tests" / "fixtures" / "feeds"


def add(db, name, product, version=None, vendor=""):
    asset, errors, _ = editing.save_asset(db, 1, {
        "name": name, "asset_type": "server", "criticality_tier": "high", "internet_facing": "yes",
        "loss_low_inr": 100000, "loss_likely_inr": 500000, "loss_high_inr": 2000000,
        "software": [{"vendor": vendor, "product": product, "version": version}]})
    assert not errors, errors
    return asset["id"]


def check_of(db, asset_id):
    recalculate_risk(db)
    return next(a for a in editing.list_inventory(db, 1) if a["id"] == asset_id)["check"]


def save_feed_copies(kev=True):
    """Saved feed copies, as the nightly refresh leaves them in data/feeds: FortiOS from NVD, and CISA KEV."""
    answer = json.loads((FIXTURES / "nvd_fortios.json").read_text())
    adapters.write_cache(adapters.FeedResult(answer, "nvd", "2026-12-01T00:00:00+00:00", None), f"product-{FORTIOS}")
    if kev:
        catalogue = json.loads((FIXTURES / "kev.json").read_text())
        catalogue["vulnerabilities"].append({"cveID": "CVE-2024-21762", "vendorProject": "Fortinet", "product": "FortiOS",
                                             "dateAdded": "2024-02-09"})
        adapters.write_cache(adapters.FeedResult(catalogue, "kev", "2026-12-01T00:00:00+00:00", None), "catalog")


# ---------- end-of-life rules ----------
def test_r1a_eol_rules_have_a_date_a_source_and_cover_the_sme_list():
    data = json.loads(eol.RULES_FILE.read_text())
    for rule in data["rules"]:
        date.fromisoformat(rule["eol"])
        assert rule["source"].startswith("https://") and rule["name"] and isinstance(rule["estimate"], bool)
    names = " ".join(r["name"] for r in data["rules"])
    for needed in ("Windows 7", "Windows 8.1", "Windows 10", "Windows Server 2012", "Windows Server 2016", "Office 2013",
                   "Office 2016", "Office 2019", "Java 8", "PHP 7.4", "WordPress 4.6", "Tally.ERP 9", "FortiOS 7.0",
                   "Android 12", "iOS 14", "MySQL 5.7", "Python 2.7", "CentOS 7", "Ubuntu 18.04"):
        assert needed in names, needed
    assert next(r for r in data["rules"] if r["name"] == "Tally.ERP 9")["estimate"] is True   # no firm vendor date


def test_r1a_eol_lookup_by_version_and_by_name():
    on = date(2026, 12, 4)
    assert eol.software_eol("", "Windows 10", None, on)["eol_date"] == "2025-10-14"
    assert eol.software_eol("Microsoft", "Windows", "10", on)["state"] == "ended"
    assert eol.software_eol("", "FortiOS", "7.0.12", on)["name"] == "FortiOS 7.0"
    assert eol.software_eol("", "FortiOS", "7.4.3", on)["state"] == "supported"
    assert eol.software_eol("", "Java", "1.8.0_361", on)["name"] == "Java 8 (Oracle)"
    assert eol.software_eol("", "Office 2016", None, on)["state"] == "ended"
    assert eol.software_eol("", "WordPress", "6.4.2", on) is None
    assert eol.software_eol("", "WordPress", "3.7.1", on)["name"] == "WordPress 3.7"   # longest branch wins over "3"
    assert eol.software_eol("", "Windows Server", "2016", on)["state"] == "ends_soon"
    assert eol.software_eol("", "Windows Server", "2016", date(2025, 1, 1))["state"] == "supported"
    assert eol.software_eol("", "Microsoft 365", None, on) is None   # cloud: the provider keeps it current


@given(st.from_regex(r"[0-9]{1,2}(\.[0-9]{1,2}){0,2}", fullmatch=True))
def test_r1a_eol_branch_never_matches_a_longer_number(version):
    """"7.0" fits 7.0 and 7.0.12 but never 7.01 or 17.0: the next character after the branch is not a digit."""
    for rule in eol.rules():
        cycle = rule.get("cycle")
        if cycle and eol._fits(cycle, version):
            rest = version[len(cycle):]
            assert version.startswith(cycle) and (not rest or not rest[0].isdigit())


# ---------- statuses ----------
def test_r1a_windows_10_is_out_of_support_and_raises_likelihood(stored_db):
    with Session(stored_db) as db:
        asset_id = add(db, "Reception PC", "Windows 10", "22H2")
        check = check_of(db, asset_id)
        assert (check["status"], check["label"]) == ("out_of_support", "Out of support")
        assert check["eol"][0]["eol_date"] == "2025-10-14" and check["eol"][0]["source"].startswith("https://")
        from app.db.models import Asset
        from app.risk.lambda_rule import EOL_FACTOR, asset_lambda
        asset = db.get(Asset, asset_id)
        rate = asset_lambda(asset, {}, {})
        assert rate["eol"] == ["Windows 10"] and any(step["value"] == EOL_FACTOR for step in rate["steps"])
        assert "out of support" in rate["text"]


def test_r1a_fortios_7_0_12_shows_out_of_support_and_the_actively_exploited_problem(stored_db):
    save_feed_copies()
    with Session(stored_db) as db:
        asset_id = add(db, "Clinic firewall", "FortiOS", "7.0.12", vendor="Fortinet")
        check = check_of(db, asset_id)   # saved NVD copy used at once: no internet needed
        assert check["status"] == "out_of_support"
        assert check["label"] == "Out of support · 1 problem found · 1 actively exploited"
        assert check["software"][0]["cve_ids"] == ["CVE-2024-21762"]


def test_r1a_supported_fortios_with_a_kev_hole_shows_problems_and_a_fixed_one_is_checked(stored_db):
    save_feed_copies()
    with Session(stored_db) as db:
        load_other_names(db, FORTIOS)
        hit = add(db, "Firewall A", "FortiGate", "7.4.1")
        fixed = add(db, "Firewall B", "FortiGate", "7.4.5")
        assert check_of(db, hit)["label"] == "1 problem found · 1 actively exploited"
        ok = check_of(db, fixed)
        assert (ok["status"], ok["label"]) == ("checked_ok", "Checked – no known problems")


def test_r1a_fortios_without_any_saved_data_is_never_checked(stored_db):
    with Session(stored_db) as db:
        asset_id = add(db, "Firewall", "FortiOS", "7.4.5")
        assert check_of(db, asset_id)["status"] == "not_checked"   # offline, nothing saved: honest
        lookup.state[FORTIOS] = "queued"
        assert check_of(db, asset_id)["label"] == "Checking…"


def test_r1a_custom_unknown_cloud_and_no_version(stored_db):
    with Session(stored_db) as db:
        hms = check_of(db, add(db, "Hospital system", "CityCare HMS (custom)"))
        assert (hms["status"], hms["label"]) == ("cant_check", "Can't check automatically")
        assert "vendor" in hms["advice"]
        tally = check_of(db, add(db, "Accounts PC", "Tally Prime", "5.0"))
        assert tally["status"] == "cant_check" and "TallyPrime" in tally["advice"]
        wp = check_of(db, add(db, "Website", "WordPress"))
        # deep test: an internet-facing WordPress with no version is often attacked, so the label says so
        assert wp["status"] == "version_needed" and wp["label"] in ("Version needed to check", "Version needed: WordPress is often attacked")
        assert wp["label"].startswith("Version needed")
        assert "Dashboard → Updates" in wp["advice"]
        for i, name in enumerate(("Microsoft 365", "Gmail", "Google Workspace", "WhatsApp Business", "Razorpay", "Zoho")):
            cloud = check_of(db, add(db, f"Cloud {i}", name))
            assert (cloud["status"], cloud["label"]) == ("managed", "Managed by provider"), name
        tally9 = check_of(db, add(db, "Old accounts PC", "Tally ERP 9"))
        assert tally9["status"] == "out_of_support" and tally9["eol"][0]["estimate"] is True


def test_r1a_queue_uses_the_saved_copy_and_offline_marks_not_checked(stored_db):
    with Session(stored_db) as db:
        add(db, "Firewall", "FortiOS", "7.4.1")
    lookup.state[FORTIOS] = "queued"
    lookup.run_queue()   # offline in tests and nothing saved: failed, retried at the nightly refresh
    assert lookup.state[FORTIOS] == "failed"
    save_feed_copies(kev=False)
    lookup.state[FORTIOS] = "queued"
    lookup.run_queue()   # NVD down, but a saved copy exists: used
    assert lookup.state[FORTIOS] == "done"
    with Session(stored_db) as db:
        assert lookup.has_ranges(db, FORTIOS)


def test_r1a_api_status_and_end_of_life_for_the_action_plan(stored_db):
    from app.api import inventory as inventory_api
    from tests.fake_request import OWNER, as_user
    with Session(stored_db) as db:
        add(db, "Reception PC", "Windows 10")
        recalculate_risk(db)
    items = inventory_api.end_of_life(OWNER)["items"]
    win = next(i for i in items if i["asset_name"] == "Reception PC")
    assert win["product"] == "Windows 10" and win["state"] == "ended" and win["days"] < 0
    assert set(win) == {"asset_id", "asset_name", "software", "version", "product", "eol_date", "state", "days", "source", "estimate", "note"}
    statuses = {a["asset_name"]: a["status"] for a in inventory_api.inventory_status(OWNER)["assets"]}
    assert statuses["Reception PC"] == "out_of_support"
    assert inventory_api.end_of_life(as_user(org_id=2))["items"] == []   # another organisation sees nothing of ours


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture], max_examples=60)
@given(product=st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), min_size=1, max_size=24),
       version=st.one_of(st.none(), st.from_regex(r"[0-9]{1,2}(\.[0-9]{1,2}){0,2}", fullmatch=True)))
def test_r1a_never_checked_unless_really_checked(stored_db, product, version):
    """Whatever is typed: "checked" only for a recognised, non-cloud product with an NVD name, a version and data."""
    with Session(stored_db) as db:
        software = SimpleNamespace(id=-1, vendor="", product=product, version=version, cve_list=[])
        result = link_status(db, "no-such-asset", software, "known" if version else "missing")
        if result["status"] == "checked_ok":
            found = match("", product)
            assert found and found.cpe and not found.cloud and version
            assert lookup.lookup_state(db, found.cpe) == "ready"
        assert result["label"] != "Up to date"
