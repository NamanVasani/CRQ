"""Software table (S2-T6): one row per software item on one asset, added, edited and deleted singly.

Rules (docs/STAGE2_GUIDE.md, S2-T6):
- the same validate_software as the CSV import and the asset form;
- never assume a version: a row needs a version OR an explicit "I don't know" (version_unknown);
- shared software rows are never changed in place: editing moves this asset's link to the right
  software row (created if new), so other assets are untouched;
- adding many rows is all or nothing, like the CSV import.
"""
from sqlalchemy import delete, func, insert, select

from app.db.models import Asset, Software, asset_software
from app.inventory.catalogue import find
from app.inventory.store import get_or_create_software
from app.inventory.validation import software_key, validate_software

MAX_ROWS = 200
PICK_A_VERSION = "pick a version, type one, or choose \"I don't know my version\""


def list_rows(db, org_id, text="", asset_id=None):
    """One org's software rows (S7-T2: never another org's)."""
    query = (select(asset_software.c.asset_id, Asset.name, asset_software.c.software_id, Software.vendor,
                    Software.product, Software.version, asset_software.c.source,
                    asset_software.c.version_status, asset_software.c.in_catalogue)
             .join(Asset, Asset.id == asset_software.c.asset_id)
             .join(Software, Software.id == asset_software.c.software_id)
             .where(Asset.org_id == org_id)
             .order_by(func.lower(Asset.name), func.lower(Software.product), Software.id))
    if asset_id:
        query = query.where(asset_software.c.asset_id == asset_id)
    text = (text or "").strip().lower()
    if text:
        like = f"%{text}%"
        query = query.where(func.lower(Asset.name).like(like) | func.lower(Software.vendor).like(like)
                            | func.lower(Software.product).like(like) | func.lower(func.coalesce(Software.version, "")).like(like))
    return [{"asset_id": a, "asset_name": n, "software_id": s, "vendor": v, "product": p, "version": ver,
             "source": src, "version_status": status or ("known" if ver is not None else "missing"),
             "in_catalogue": bool(listed) if listed is not None else find(v, p) is not None}
            for a, n, s, v, p, ver, src, status, listed in db.execute(query)]


def check_row(db, org_id, item):
    """Validate one row. Returns (clean dict with asset_id and version_status, errors, warnings)."""
    if not isinstance(item, dict):
        return None, ["send each row as a JSON object"], []
    errors = []
    asset_id = str(item.get("asset_id") or "")
    if not asset_id:
        errors.append("asset is missing (choose which asset the program is installed on)")
    elif db.scalar(select(Asset.id).where(Asset.id == asset_id, Asset.org_id == org_id)) is None:
        errors.append("asset not found")
    unknown = item.get("version_unknown", False)
    if not isinstance(unknown, bool):
        errors.append("version_unknown must be true or false")
        unknown = False
    clean, software_errors, warnings = validate_software(item)
    errors += software_errors
    if clean is None:
        if not software_errors:
            errors.append("program is missing")
        return None, errors, []
    if unknown and clean["version"]:
        errors.append(f"{clean['product']}: give a version or choose \"I don't know\", not both")
    elif not unknown and not clean["version"]:
        errors.append(f"{clean['product']}: {PICK_A_VERSION}")
    if unknown:
        warnings = [f"version of {clean['product']} is unknown (you chose \"I don't know\"; add it later so CRQ can check it for known security holes)"]
    clean.update(asset_id=asset_id, version_status="owner_unknown" if unknown else "known")
    return clean, errors, warnings


def _linked(db, org_id, asset_id, software_id):
    """The link, only if its asset belongs to this org."""
    return db.execute(select(asset_software).join(Asset, Asset.id == asset_software.c.asset_id)
                      .where(asset_software.c.asset_id == asset_id, asset_software.c.software_id == software_id,
                             Asset.org_id == org_id)).first()


def _existing_keys(db, asset_id, skip_software_id=None):
    query = (select(Software).join(asset_software, asset_software.c.software_id == Software.id)
             .where(asset_software.c.asset_id == asset_id))
    return {software_key({"vendor": s.vendor, "product": s.product, "version": s.version}): s.id
            for s in db.scalars(query) if s.id != skip_software_id}


def _link(db, clean, source):
    software = get_or_create_software(db, clean["vendor"], clean["product"], clean["version"])
    db.flush()
    db.execute(insert(asset_software).values(
        asset_id=clean["asset_id"], software_id=software.id, source=source,
        version_status=clean["version_status"], in_catalogue=find(clean["vendor"], clean["product"]) is not None))
    return software.id


def add_rows(db, org_id, items):
    """Add many rows, all or nothing. Returns (ok, errors, warnings, number added)."""
    if not isinstance(items, list) or not items or len(items) > MAX_ROWS:
        return False, [f"send a list of 1 to {MAX_ROWS} rows"], [], 0
    errors, warnings, planned, seen = [], [], [], set()
    for number, item in enumerate(items, start=1):
        clean, row_errors, row_warnings = check_row(db, org_id, item)
        errors += [f"row {number}: {message}" for message in row_errors]
        warnings += [f"row {number}: {message}" for message in row_warnings]
        if row_errors:
            continue
        key = (clean["asset_id"], *software_key(clean))
        if key in seen or software_key(clean) in _existing_keys(db, clean["asset_id"]):
            errors.append(f"row {number}: {clean['product']} {clean['version'] or ''} is already on this asset".replace("  ", " "))
            continue
        seen.add(key)
        planned.append(clean)
    if errors:
        return False, errors, warnings, 0
    for clean in planned:
        _link(db, clean, "manual")
    db.commit()
    return True, [], warnings, len(planned)


def edit_row(db, org_id, asset_id, software_id, item):
    """Change one row. The asset's link moves to the right software row; the shared row is untouched.
    The row keeps its data source. Returns (row or None, errors, warnings)."""
    old = _linked(db, org_id, asset_id, software_id)
    if old is None:
        return None, ["software row not found"], []
    clean, errors, warnings = check_row(db, org_id, {**(item if isinstance(item, dict) else {}), "asset_id": asset_id})
    if errors:
        return None, errors, warnings
    if software_key(clean) in _existing_keys(db, asset_id, skip_software_id=software_id):
        return None, [f"{clean['product']} {clean['version'] or ''} is already on this asset".replace("  ", " ")], warnings
    db.execute(delete(asset_software).where(asset_software.c.asset_id == asset_id,
                                            asset_software.c.software_id == software_id))
    new_id = _link(db, clean, old.source or "manual")
    db.commit()
    row = next(r for r in list_rows(db, org_id, asset_id=asset_id) if r["software_id"] == new_id)
    return row, [], warnings


def delete_row(db, org_id, asset_id, software_id):
    """Remove the software from this asset only. The shared software row stays for other assets."""
    if _linked(db, org_id, asset_id, software_id) is None:
        return False
    result = db.execute(delete(asset_software).where(asset_software.c.asset_id == asset_id,
                                                     asset_software.c.software_id == software_id))
    db.commit()
    return result.rowcount > 0
