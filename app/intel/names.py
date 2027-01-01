"""Name matcher (S3-T5): which product does a typed name mean? Rule-based, no guessing.

Customers type names their own way: "MS Excel", "Microsoft Excel 2019", "excel". The matcher:
1. cleans the name: lower case, punctuation to spaces, drops filler words ("software",
   "edition", "64-bit" …);
2. looks it up in a name list built from the inventory catalogue (S2-T6) plus app/intel/aliases.json:
   each product's name, its aliases, and "vendor + name";
3. if that fails, tries again without the vendor's name at the front and without a trailing
   year or version ("Microsoft Excel 2019" -> "excel").

A wrong match is worse than no match: a wrong product gives false alarms or false comfort,
while "no match" is shown honestly as "not checked". So:
- a name that fits two different products (e.g. "Payment Gateway") is NOT matched unless the
  vendor settles it;
- a given vendor that contradicts the product's vendor gives no match;
- there is no fuzzy "closest spelling" guess.
"""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.inventory.catalogue import products as catalogue_products

ALIASES_FILE = Path(__file__).with_name("aliases.json")
FILLER = {"software", "edition", "version", "ver", "app", "application", "x64", "x86", "64bit", "32bit",
          "64", "bit", "32", "the", "inc", "ltd", "corp", "corporation", "pvt", "limited"}
VENDOR_ALIASES = {"ms": "microsoft", "msft": "microsoft", "apache software foundation": "apache",
                  "the apache software foundation": "apache", "aws": "amazon", "amazon web services": "amazon"}


@dataclass(frozen=True)
class NameMatch:
    entry_id: str
    vendor: str
    product: str
    cpe: str | None
    cloud: bool
    method: str
    # C5: every NVD name of the product ("cpe" first). NVD splits some products over several names (Adobe Reader is
    # acrobat_reader AND acrobat_reader_dc); CRQ reads all of them, and the product is checked only when all are loaded.
    cpes: tuple = ()


def cpes_of(entry):
    """Every NVD name of a catalogue entry, the main one first; () when CRQ has none."""
    return tuple(dict.fromkeys([entry["cpe"], *entry.get("more_cpes", [])])) if entry.get("cpe") else ()


def clean(text):
    """"Microsoft® Excel (64-bit)" -> "microsoft excel"."""
    text = (text or "").lower().replace("64-bit", "64bit").replace("32-bit", "32bit")
    text = re.sub(r"[^a-z0-9+.]+", " ", text)
    text = re.sub(r"(?<![0-9])\.|\.(?![0-9])", " ", text)   # dots only stay inside numbers
    words = [word for word in text.split() if word not in FILLER]
    return " ".join(words)


def clean_vendor(text):
    vendor = clean(text)
    return VENDOR_ALIASES.get(vendor, vendor)


def strip_version(text):
    """Drop trailing years / version numbers: "excel 2019" -> "excel", "log4j 2.14.1" -> "log4j"."""
    words = text.split()
    while len(words) > 1 and re.fullmatch(r"v?\d+(\.\d+)*[a-z]?", words[-1]):
        words.pop()
    return " ".join(words)


@lru_cache(maxsize=1)
def entries():
    """Every known product: the catalogue (with extra aliases) plus the extra products."""
    extra = json.loads(ALIASES_FILE.read_text())
    more_aliases, cloud_ids = extra.get("catalogue_aliases", {}), set(extra.get("cloud_catalogue_ids", []))
    more_cpes = extra.get("more_cpes", {})
    result = []
    for entry in catalogue_products():
        result.append({**entry, "aliases": [*entry["aliases"], *more_aliases.get(entry["id"], [])],
                       "cloud": entry["id"] in cloud_ids})
    result += [{"cloud": False, **entry} for entry in extra["products"]]
    return tuple({**entry, "more_cpes": more_cpes.get(entry["id"], [])} for entry in result)


@lru_cache(maxsize=1)
def name_index():
    """clean name -> set of entry ids."""
    index = {}
    for entry in entries():
        vendor = clean_vendor(entry["vendor"])
        for name in [entry["product"], *entry["aliases"]]:
            for key in {clean(name), f"{vendor} {clean(name)}".strip()}:
                if key:
                    index.setdefault(key, set()).add(entry["id"])
    return index


def _by_id(entry_id):
    return next(entry for entry in entries() if entry["id"] == entry_id)


def _vendor_fits(entry, vendor):
    if not vendor:
        return True
    own = clean_vendor(entry["vendor"])
    return vendor == own or vendor in own.split() or own in vendor.split()


def _without_vendor(text):
    vendors = sorted({clean_vendor(entry["vendor"]) for entry in entries()} | set(VENDOR_ALIASES), key=len, reverse=True)
    for vendor in vendors:
        if vendor and text.startswith(vendor + " "):
            return text[len(vendor) + 1:], VENDOR_ALIASES.get(vendor, vendor)
    return None, None


def match(vendor, product):
    """The product a vendor + product name means, or None when not sure (remembered: the lists never change while running)."""
    return _match(vendor or "", product or "")


@lru_cache(maxsize=8192)
def _match(vendor, product):
    vendor_key, product_key = clean_vendor(vendor), clean(product)
    if not product_key:
        return None
    attempts = [(product_key, "name or alias")]
    if vendor_key:
        attempts.append((f"{vendor_key} {product_key}", "vendor + name"))
    stripped = strip_version(product_key)
    if stripped != product_key:
        attempts.append((stripped, "name without version"))
    rest, named_vendor = _without_vendor(stripped)
    if rest:
        attempts += [(rest, "name without vendor"), (strip_version(rest), "name without vendor or version")]
        if vendor_key and named_vendor != vendor_key and not vendor_key.startswith(named_vendor):
            return None   # "Microsoft Excel" typed with vendor "Oracle": contradictory, don't guess
        vendor_key = vendor_key or named_vendor
    for key, method in attempts:
        ids = name_index().get(key, set())
        fitting = sorted(i for i in ids if _vendor_fits(_by_id(i), vendor_key))
        if len(fitting) == 1:
            entry = _by_id(fitting[0])
            return NameMatch(entry["id"], entry["vendor"], entry["product"], entry.get("cpe"), bool(entry.get("cloud")), method,
                             cpes_of(entry))
        if len(fitting) > 1:
            return None   # fits two products: no match rather than a wrong one
    return None
