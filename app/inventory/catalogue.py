"""Local software catalogue (S2-T6): helps owners type program names and versions correctly.

catalogue.json is a small hand-kept list of products common in Indian small businesses. It works
fully offline. Its versions are SUGGESTIONS only: CRQ never fills in a version by itself. The
"cpe" field (NVD product name) is stored for Stage 3; nothing here matches CVEs.

Suggestions also include software already in the customer's own inventory.
"""
import json
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select

from app.db.models import Asset, Software, asset_software

CATALOGUE_FILE = Path(__file__).with_name("catalogue.json")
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


def versions(db, org_id, entry_id):
    entry = by_id(entry_id)
    return None if entry is None else suggestion(db, org_id, entry)["versions"]
