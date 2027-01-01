"""Rebuild the version lists of the offline software catalog (My Business > Add manually).

Run:  python scripts/build_catalog_versions.py

- adds real release versions (old and new) for common business software (EXTRA below; no made-up versions);
- adds the "Windows" and "Windows Server" families so one pick lists every Windows / Server version;
- sorts every list newest first with version_key() (the same rule as versionKey() in app/web/static/js/mybusiness.js);
- writes "eol": {version: "YYYY-MM-DD"} from app/intel/eol_rules.json (the same matcher CRQ uses), so the
  dropdown can mark versions that are out of support.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CATALOG = ROOT / "app" / "web" / "static" / "catalog" / "software-catalog.json"
# newer real releases fetched from official sources by scripts/fetch_catalog_releases.py (endoflife.date, Apache, Tally, JetBrains)
FETCHED = ROOT / "scripts" / "catalog_releases.json"
MAX_FETCHED = 10
MAX_PATCHES = 15


def fetched_releases():
    if not FETCHED.is_file():
        return {}
    # at most the newest MAX_FETCHED per product, so a browser with a new number every month keeps a short list
    return {tuple(key.split("|", 1)): sort_newest_first(versions)[:MAX_FETCHED]
            for key, versions in json.loads(FETCHED.read_text())["versions"].items()}


def patch_releases():
    """H3: the newest patch release of each release line (at most MAX_PATCHES per product, newest first)."""
    data = json.loads(FETCHED.read_text()) if FETCHED.is_file() else {}
    return {tuple(key.split("|", 1)): sort_newest_first(versions)[:MAX_PATCHES] for key, versions in data.get("patches", {}).items()}


# version names without numbers, and how new they are (same table as NAMED in mybusiness.js)
NAMED = {"xp": [5, 1], "vista": [6, 0], "rtm": [0], "x": [10], "xi": [11], "dc": [2015], "se": [2025]}


def version_key(version):
    """"11" > "10" > "8.1" > "8"; "2.10" > "2.9"; "2012 R2" > "2012"; "22H2" (= 2210) > "2004" > "1909"."""
    text = str(version).strip().lower()
    if text in NAMED:
        return NAMED[text]
    text = re.sub(r"(\d{2})h([12])", lambda m: str(int(m.group(1)) * 100 + (4 if m.group(2) == "1" else 10)), text)
    numbers = [int(n) for n in re.findall(r"\d+", text)]
    return numbers or [-1]


def sort_newest_first(versions):
    return sorted(versions, key=version_key, reverse=True)


# real releases, from the makers' release / lifecycle pages (and app/intel/eol_rules.json)
EXTRA = {
    ("Microsoft", "Windows 11"): ["26H2", "26H1", "25H2", "24H2", "23H2", "22H2", "21H2"],
    ("Microsoft", "Windows 10"): ["22H2", "21H2", "21H1", "20H2", "2004", "1909", "1903", "1809", "1803", "1709", "1703", "1607", "1511", "1507"],
    ("Microsoft", "Windows 7"): ["SP1", "RTM"],
    ("Microsoft", "Office"): ["2024", "2021", "2019", "2016", "2013", "2010", "2007", "2003"],
    ("Microsoft", "Outlook"): ["2024", "2021", "2019", "2016", "2013", "2010"],
    ("Microsoft", "Excel"): ["2024", "2021", "2019", "2016", "2013", "2010"],
    ("Microsoft", "Exchange Server"): ["SE", "2019", "2016", "2013", "2010", "2007"],
    ("Microsoft", "SharePoint Server"): ["SE", "2019", "2016", "2013", "2010"],
    ("Microsoft", "SQL Server"): ["2025", "2022", "2019", "2017", "2016", "2014", "2012", "2008 R2", "2008"],
    ("Microsoft", "Internet Explorer"): ["11", "10", "9", "8", "7", "6"],
    ("Microsoft", "Edge"): ["138", "131", "120", "109"],
    ("Microsoft", ".NET"): ["10.0", "9.0", "8.0", "7.0", "6.0", "5.0", "3.1"],
    ("Microsoft", ".NET Framework"): ["4.8.1", "4.8", "4.7.2", "4.6.2", "4.5.2", "3.5"],
    ("Google", "Chrome"): ["138", "131", "120", "116", "109", "100"],
    ("Google", "Android"): ["16", "15", "14", "13", "12", "11", "10", "9"],
    ("Apple", "macOS"): ["26", "15", "14", "13", "12", "11", "10.15", "10.14", "10.13"],
    ("Apple", "iOS"): ["26", "18", "17", "16", "15", "14", "13", "12"],
    ("Apple", "iPadOS"): ["26", "18", "17", "16", "15"],
    ("Canonical", "Ubuntu"): ["24.04", "22.04", "20.04", "18.04", "16.04", "14.04"],
    ("Debian", "Debian"): ["13", "12", "11", "10", "9", "8"],
    ("Mozilla", "Firefox"): ["140", "133", "128", "115", "102", "91", "78"],
    ("Mozilla", "Thunderbird"): ["140", "128", "115", "102", "91"],
    ("Adobe", "Acrobat Reader"): ["2026.002.21901", "2026.001.21662", "2026.001.21651", "2026.001.21431", "2026.001.21411",   # fix releases in Adobe's bulletins (NVD)
                                  "2025.001.21288", "2025.001.20997", "2025.001.20693", "2024.005.20320", "2024.003.20112",
                                  "2020.005.30838", "2020.005.30791", "2024", "2020", "2017", "DC", "XI", "X"],
    ("Oracle", "Java (JRE)"): ["25", "21", "17", "11", "8", "7", "6"],
    ("Oracle", "MySQL"): ["9.0", "8.4", "8.0", "5.7", "5.6", "5.5", "5.1"],
    ("PostgreSQL", "PostgreSQL"): ["18", "17", "16", "15", "14", "13", "12", "11", "10", "9.6"],
    ("Redis", "Redis"): ["8.0", "7.4", "7.2", "7.0", "6.2", "6.0", "5.0"],
    ("Apache", "Apache HTTP Server"): ["2.4.63", "2.4.62", "2.4.58", "2.4.54", "2.4.51", "2.4.49", "2.2", "2.0"],
    ("F5", "nginx"): ["1.28", "1.27", "1.26", "1.24", "1.22", "1.20", "1.18", "1.16", "1.14"],
    ("PHP Group", "PHP"): ["8.4", "8.3", "8.2", "8.1", "8.0", "7.4", "7.3", "7.2", "7.1", "7.0", "5.6"],
    ("Python Software Foundation", "Python"): ["3.13", "3.12", "3.11", "3.10", "3.9", "3.8", "3.7", "3.6", "2.7"],
    ("OpenJS Foundation", "Node.js"): ["24", "22", "20", "18", "16", "14", "12"],
    ("WordPress", "WordPress"): ["6.8", "6.7", "6.6", "6.5", "6.4", "6.3", "6.2", "6.1", "6.0", "5.9", "5.8", "5.0", "4.9"],
    ("Tally Solutions", "Tally.ERP 9"): ["6.6.3", "6.6.2", "6.6.1", "6.6", "6.5.5", "6.5", "6.4", "6.3", "6.2", "6.1", "6.0"],
    ("AnyDesk", "AnyDesk"): ["9", "8", "7", "6", "5"],
    ("TeamViewer", "TeamViewer"): ["15", "14", "13", "12", "11"],
    ("Zoom", "Zoom Workplace"): ["6", "5"],
    ("Fortinet", "FortiOS"): ["7.6", "7.4", "7.2", "7.0", "6.4", "6.2", "6.0", "5.6"],
    ("Fortinet", "FortiGate"): ["7.6", "7.4", "7.2", "7.0", "6.4", "6.2", "6.0"],
    ("Fortinet", "FortiClient"): ["7.4", "7.2", "7.0", "6.4", "6.2"],
    ("Apache", "Tomcat"): ["11", "10.1", "10.0", "9.0", "8.5", "8.0", "7.0"],
    ("OpenSSL", "OpenSSL"): ["3.5", "3.4", "3.3", "3.2", "3.1", "3.0", "1.1.1", "1.0.2"],
    ("MariaDB", "MariaDB"): ["11.4", "10.11", "10.6", "10.5", "10.4", "10.3"],
    ("MongoDB", "MongoDB"): ["8.0", "7.0", "6.0", "5.0", "4.4", "4.2", "4.0"],
    ("VideoLAN", "VLC media player"): ["3.0", "2.2"],
    ("SQLite", "SQLite"): ["3"],
}
NEW_PRODUCTS = [   # (insert before this product, new entry)
    ("Windows 11", {"vendor": "Microsoft", "product": "Windows", "category": "os",
                    "versions": ["11", "10", "8.1", "8", "7", "Vista", "XP"], "cpe": None, "managed": False}),
    ("Windows Server 2025", {"vendor": "Microsoft", "product": "Windows Server", "category": "server-os",
                             "versions": ["2025", "2022", "2019", "2016", "2012 R2", "2012", "2008 R2", "2008", "2003 R2", "2003"],
                             "cpe": None, "managed": False}),
]


def build(data):
    from app.intel import eol, names
    products = data["products"]
    fetched, patches = fetched_releases(), patch_releases()
    for before, entry in NEW_PRODUCTS:
        if not any(p["vendor"] == entry["vendor"] and p["product"] == entry["product"] for p in products):
            at = next(i for i, p in enumerate(products) if p["product"] == before)
            products.insert(at, dict(entry))
    for item in products:
        exact = set(patches.get((item["vendor"], item["product"]), []))
        extra = [*EXTRA.get((item["vendor"], item["product"]), []), *fetched.get((item["vendor"], item["product"]), []),
                 *patches.get((item["vendor"], item["product"]), [])]
        oldest = min((version_key(v) for v in item["versions"]), default=[])   # no patch of a line older than all the others
        merged = list(dict.fromkeys([*item["versions"], *(v for v in extra if v not in exact or version_key(v) >= oldest)]))
        item["versions"] = sort_newest_first(merged)
        item.pop("eol", None)
        found = names.match(item["vendor"], item["product"])
        item["cpe"] = found.cpe if found else None   # the NVD name CRQ uses, from the same matcher as the weakness check
        if found and not found.cloud:
            ends = {}
            for version in item["versions"]:
                rule = eol.find_rule(found.entry_id, item["product"], version)
                if rule:
                    ends[version] = rule["eol"]
            if ends:
                item["eol"] = ends
    data["note"] = ("FIX-M1 / MB-2: the Software -> Version picker on My Business > Add manually. Works offline. vendor/product "
                    "resolve with app/intel/names.py; cpe: the NVD name CRQ uses (null = CRQ does not check this product yet); managed: a "
                    "service the provider patches. versions: real releases, newest first (scripts/build_catalog_versions.py). "
                    "eol: the date security fixes stop for that version (from app/intel/eol_rules.json).")
    return data


if __name__ == "__main__":
    data = build(json.loads(CATALOG.read_text()))
    CATALOG.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    with_versions = sum(1 for p in data["products"] if p["versions"])
    print(f"{len(data['products'])} products, {with_versions} with versions")
