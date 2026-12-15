"""MB-2: the offline software catalog behind My Business > Add manually.

Every version list is stored newest first, sorted with the same rule the screen uses (version_key in
scripts/build_catalog_versions.py = versionKey in app/web/static/js/mybusiness.js; the browser test checks the JS
gives the same order), and the "out of support" dates come from app/intel/eol_rules.json.
"""
import json
from pathlib import Path

from app.intel import eol, names
from scripts.build_catalog_versions import EXTRA, build, sort_newest_first, version_key

CATALOG = Path(__file__).parents[1] / "app" / "web" / "static" / "catalog" / "software-catalog.json"


def products():
    return json.loads(CATALOG.read_text())["products"]


def test_version_key_orders_real_version_names():
    assert sort_newest_first(["8", "10", "8.1", "11", "7", "XP", "Vista"]) == ["11", "10", "8.1", "8", "7", "Vista", "XP"]
    assert sort_newest_first(["2.9", "2.10", "2.1"]) == ["2.10", "2.9", "2.1"]
    assert sort_newest_first(["Server 2019", "Server 2022", "Server 2016"]) == ["Server 2022", "Server 2019", "Server 2016"]
    assert sort_newest_first(["2012", "2012 R2", "2016"]) == ["2016", "2012 R2", "2012"]
    assert sort_newest_first(["1909", "22H2", "2004", "20H2", "21H1"]) == ["22H2", "21H1", "20H2", "2004", "1909"]
    assert sort_newest_first(["23H2", "24H2", "25H2"]) == ["25H2", "24H2", "23H2"]
    assert sort_newest_first(["1.1.1", "3.0", "1.0.2"]) == ["3.0", "1.1.1", "1.0.2"]
    assert version_key("19c") < version_key("23ai")


def test_every_catalog_version_list_is_newest_first_and_unique():
    for item in products():
        assert item["versions"] == sort_newest_first(item["versions"]), item["product"]
        assert len(item["versions"]) == len(set(item["versions"])), item["product"]


def test_catalog_is_already_built_and_has_versions_for_common_business_software():
    data = json.loads(CATALOG.read_text())
    assert build(json.loads(CATALOG.read_text())) == data, "run: python scripts/build_catalog_versions.py"
    with_versions = [p for p in data["products"] if p["versions"]]
    assert len(with_versions) >= 150
    by_name = {(p["vendor"], p["product"]): p for p in data["products"]}
    for key in EXTRA:
        assert by_name[key]["versions"], key
    windows = by_name[("Microsoft", "Windows")]["versions"]
    assert windows.index("11") < windows.index("10") < windows.index("8.1") < windows.index("8") < windows.index("XP")


def test_eol_dates_match_the_eol_rules():
    for item in products():
        found = names.match(item["vendor"], item["product"])
        for version, end in item.get("eol", {}).items():
            assert version in item["versions"]
            assert eol.find_rule(found.entry_id, item["product"], version)["eol"] == end
    windows = next(p for p in products() if p["product"] == "Windows")
    assert windows["eol"]["10"] == "2025-10-14" and "11" not in windows["eol"]
