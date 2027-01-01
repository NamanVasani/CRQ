"""Local software catalogue (S2-T6): helps owners type program names and versions correctly.

catalogue.json is a small hand-kept list of products common in Indian small businesses. It works
fully offline. Its versions are SUGGESTIONS only: CRQ never fills in a version by itself. The
"cpe" field (NVD product name) is stored for Stage 3; nothing here matches CVEs.

Suggestions also include software already in the customer's own inventory.
"""
import json
from functools import cmp_to_key, lru_cache
from pathlib import Path

from sqlalchemy import select

from app.db.models import Asset, Software, asset_software

CATALOGUE_FILE = Path(__file__).with_name("catalogue.json")
# the bigger offline list behind My Business > Add manually (real releases, newest first, scripts/build_catalog_versions.py)
RELEASES_FILE = Path(__file__).parents[1] / "web" / "static" / "catalog" / "software-catalog.json"
MAX_RESULTS = 10


@lru_cache(maxsize=1)
def products():
    return tuple(json.loads(CATALOGUE_FILE.read_text())["products"])


def _names(entry):
    return [entry["product"].lower(), *(alias.lower() for alias in entry["aliases"])]


def find(vendor, product):
    """The catalogue entry for vendor + product (any case; product may be an alias), or None.

    An empty vendor matches on the product name alone (old data has no vendor).
    """
    vendor, product = (vendor or "").strip().lower(), (product or "").strip().lower()
    if not product:
        return None
    for entry in products():
        if product in _names(entry) and (not vendor or vendor == entry["vendor"].lower()):
            return entry
    return None


def by_id(entry_id):
    return next((entry for entry in products() if entry["id"] == entry_id), None)


def _org_software_ids(org_id):
    """Software used on this org's assets (S7-T2: suggestions never show another org's software)."""
    return (select(asset_software.c.software_id).join(Asset, Asset.id == asset_software.c.asset_id)
            .where(Asset.org_id == org_id))


def _inventory_versions(db, org_id, vendor, product):
    query = select(Software.version).where(Software.vendor == vendor, Software.product == product,
                                           Software.version.is_not(None), Software.id.in_(_org_software_ids(org_id)))
    return list(db.scalars(query))


def suggestion(db, org_id, entry):
    versions = list(entry["versions"])
    versions += [v for v in _inventory_versions(db, org_id, entry["vendor"], entry["product"]) if v not in versions]
    return {"id": entry["id"], "vendor": entry["vendor"], "product": entry["product"],
            "versions": versions, "in_catalogue": True}


def search(db, org_id, text, limit=MAX_RESULTS):
    """Products whose name, company or alias contains `text`: names that start with it first,
    then the customer's own software that isn't in the catalogue."""
    text = (text or "").strip().lower()
    if not text:
        return []
    starts, contains = [], []
    for entry in products():
        names = _names(entry)
        if any(name.startswith(text) for name in names):
            starts.append(entry)
        elif any(text in name for name in names) or text in entry["vendor"].lower():
            contains.append(entry)
    results = [suggestion(db, org_id, entry) for entry in starts + contains]
    own = {}
    for software in db.scalars(select(Software).where(Software.id.in_(_org_software_ids(org_id))).order_by(Software.product)):
        if text in software.product.lower() or text in software.vendor.lower():
            if find(software.vendor, software.product) is None:
                item = own.setdefault((software.vendor, software.product), {
                    "id": None, "vendor": software.vendor, "product": software.product,
                    "versions": [], "in_catalogue": False})
                if software.version and software.version not in item["versions"]:
                    item["versions"].append(software.version)
    return (results + list(own.values()))[:limit]


@lru_cache(maxsize=1)
def _releases_by_entry():
    """catalogue id -> real release versions from the Add-manually list (same product via app/intel/names.py)."""
    from app.intel.names import match
    table = {}
    for item in json.loads(RELEASES_FILE.read_text())["products"]:
        found = match(item["vendor"], item["product"])
        if found and item["versions"]:
            table.setdefault(found.entry_id, []).extend(v for v in item["versions"] if v not in table.get(found.entry_id, []))
    return table


def release_versions(entry_id, vendor=None, product=None):
    """Every real release CRQ lists for the product: this catalogue plus the Add-manually list."""
    entry = known_entry(entry_id) if entry_id else (find(vendor, product) if product else None)
    own = list(entry["versions"]) if entry else []
    more = _releases_by_entry().get(entry_id or (entry or {}).get("id"), [])
    return [v for v in dict.fromkeys([*own, *more]) if v != "cloud"]


def known_entry(entry_id):
    """This catalogue's entry, else the matcher's extra product (app/intel/aliases.json, e.g. Jetty), else None."""
    from app.intel.names import entries
    found = next((e for e in entries() if e["id"] == entry_id), None)
    if found is None or (found.get("cloud") and by_id(entry_id) is None):
        return None
    return {"aliases": [], "versions": [], **found}


def fix_versions(db, entry_id):
    """Versions named as the fix (first safe version) in the weakness data for the product, without pre-releases."""
    from app.db.models import VulnRange
    entry = known_entry(entry_id) if entry_id else None
    from app.intel.names import cpes_of
    cpes = cpes_of(entry) if entry else ()
    if not cpes:
        return []
    rows = db.scalars(select(VulnRange.version_end).where(VulnRange.product.in_(cpes), VulnRange.source == "nvd",
                                                          VulnRange.end_including.is_(False),
                                                          VulnRange.version_end.is_not(None))).all()
    import re
    return sorted({v.strip() for v in rows if v and v.strip()[:1].isdigit()
                   and not re.search(r"(alpha|beta|rc|dev|pre|preview|snapshot)", v, re.I)})


def versions(db, org_id, entry_id, newer_than=None):
    """The Mark-done / Add-manually picker list: real releases, this business's own versions and the fix versions from
    the weakness data that are newer than `newer_than` (the version the system has now; without it: newer than the
    newest listed release), so the safe version CRQ asks for can always be picked. Newest first."""
    from app.intel.distro import upstream
    from app.intel.versions import compare, parse
    entry = known_entry(entry_id)
    if entry is None:
        return None
    listed = list(dict.fromkeys([*release_versions(entry_id), *suggestion(db, org_id, entry)["versions"]]))
    floor = parse(upstream(newer_than)) if newer_than else None
    if floor is None:
        keys = [k for k in (parse(v) for v in listed) if k is not None]
        floor = max(keys, key=cmp_to_key(compare)) if keys else None
    for fix in fix_versions(db, entry_id):
        key = parse(fix)
        if fix not in listed and key is not None and (floor is None or compare(key, floor) > 0):
            listed.append(fix)
    return sort_newest_first(listed)


def sort_newest_first(listed):
    """Newest first with the same rule as the picker (versionKey in mybusiness.js / scripts/build_catalog_versions.py)."""
    import re
    named = {"xp": [5, 1], "vista": [6, 0], "rtm": [0], "x": [10], "xi": [11], "dc": [2015], "se": [2025]}

    def key(version):
        text = str(version).strip().lower()
        if text in named:
            return named[text]
        text = re.sub(r"(\d{2})h([12])", lambda m: str(int(m.group(1)) * 100 + (4 if m.group(2) == "1" else 10)), text)
        return [int(n) for n in re.findall(r"\d+", text)] or [-1]
    return sorted(listed, key=key, reverse=True)
