"""The real download brings the list of EVERY NVD name of a product. Tests that are about one name say with this that the other
names were downloaded too, and hold nothing."""
import json

from app.intel import lookup, names, ranges
from app.inventory.catalogue import CATALOGUE_FILE


def _entries():
    data = json.loads(names.ALIASES_FILE.read_text())
    for product in json.loads(CATALOGUE_FILE.read_text())["products"] + data["products"]:
        yield [product["cpe"], *data["more_cpes"].get(product["id"], [])]


def load_other_names(db, cpe):
    for cpes in _entries():
        for other in cpes if cpe in cpes else ():
            if other and other != cpe and not lookup.has_ranges(db, other):
                ranges.load_product(db, other, {"vulnerabilities": [], "timestamp": "2026-12-31T00:00:00"})
    db.commit()
