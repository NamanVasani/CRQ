"""Adding, editing and deleting assets from the inventory screens (S2-T3).

Uses the same checks as the CSV import (app.inventory.validation), so both always agree.
"""
from sqlalchemy import func, select

from app.db.models import Asset, asset_cves, software_view
from app.inventory.store import get_or_create_software, new_asset_id, tag_links
from app.inventory.validation import software_key, validate_asset, validate_software

MAX_SOFTWARE_PER_ASSET = 200


def asset_details(asset):
    return {
        "id": asset.id, "name": asset.name, "asset_type": asset.asset_type,
        "criticality_tier": asset.criticality_tier, "internet_facing": asset.internet_facing,
        "owner": asset.owner, "loss_low_inr": asset.loss_low_inr, "loss_likely_inr": asset.loss_likely_inr,
        "loss_high_inr": asset.loss_high_inr, "source": asset.source,
        "software": [software_view(software) for software in asset.software],
    }


def org_asset(db, org_id, asset_id):
    """The asset with this id IF it belongs to this org, else None (S7-T2: another org's asset is "not found")."""
    return db.scalar(select(Asset).where(Asset.id == str(asset_id), Asset.org_id == org_id))


def product_unknown(product):
    """R1-B: "Website (platform unknown)", "Clinic software (custom-built)", "Custom HMS": there is no version to ask for."""
    name = (product or "").lower()
    return "unknown)" in name or "custom" in name


def list_inventory(db, org_id):
    """The org's assets; each with "loss_note" (RISK-T2): "capped at X based on your turnover" or "please check", or None."""
    from app.customer import profile   # here: app.customer imports this module
    from app.intel.software_status import asset_status
    band = profile.org_profile(db, org_id)   # R1-B: exact turnover first
    query = select(Asset).where(Asset.org_id == org_id).order_by(func.lower(Asset.name))
    # UI-W1: the My Business status badge: weaknesses counted on the asset, and whether a version is missing
    from app.customer import priority
    from app.intel import certin
    tags = certin.tags(db, org_id)   # CERT-In (Govt. of India) notes that match each system: a small tag + details
    warned = {asset_id for asset_id, found in tags.items() if any(certin.bumps_priority(m) for m in found)}
    rows = []
    for asset in db.scalars(query):
        check = asset_status(db, asset)
        rows.append((priority.sort_key(asset.criticality_tier, check, asset.name, priority.max_cvss(db, asset), asset.id in warned),
                     asset, check))
    rows.sort(key=lambda item: item[0])   # the ONE priority order (app.customer.priority)
    return [asset_details(asset) | {"loss_note": profile.loss_note(asset.loss_high_inr, band),
                                    "weaknesses": len(asset_cves(asset)),
                                    # R1-B: no version is asked for an unknown or custom-built product
                                    "needs_version": any(not software.version and not product_unknown(software.product)
                                                         for software in asset.software),
                                    # R1-A: the truthful status (checked / problems / out of support / can't check …)
                                    "check": check, "severity": priority.SEVERITY_WORDS[priority.severity(check)],
                                    "certin": tags.get(asset.id, [])}
            for _, asset, check in rows]


TAB_BY_ACTION = {"asset.add": "pick", "inventory.import": "csv", "business.wizard": "questions"}
TAB_BY_SOURCE = {"manual": "pick", "imported": "csv", "self-reported": "questions"}


def default_tab(db, org_id, assets):
    """My Business opens on the tab of the way this business added systems MOST RECENTLY (from the audit log, so it is
    the same on every browser and device): "pick", "csv" or "questions". No systems → "questions"."""
    from app.db.models import AuditEntry
    if not assets:
        return "questions"
    action = db.scalar(select(AuditEntry.action).where(AuditEntry.org_id == org_id, AuditEntry.action.in_(TAB_BY_ACTION))
                       .order_by(AuditEntry.id.desc()).limit(1))
    if action:
        return TAB_BY_ACTION[action]
    sources = [TAB_BY_SOURCE.get(asset["source"]) for asset in assets]   # no log yet (e.g. data loaded before it)
    return next((tab for tab in ("csv", "pick", "questions") if tab in sources), "questions")


def check(db, org_id, data, asset_id=None):
    """Validate one asset and its software list. Returns (details, software, errors, warnings)."""
    details, errors, warnings = validate_asset(data)
    software, seen = [], set()
    items = data.get("software") or []
    if not isinstance(items, list) or len(items) > MAX_SOFTWARE_PER_ASSET:
        return details, [], errors + [f"software must be a list of at most {MAX_SOFTWARE_PER_ASSET} items"], warnings
    for number, item in enumerate(items, start=1):
        clean, item_errors, item_warnings = validate_software(item if isinstance(item, dict) else {})
        errors += [f"software {number}: {message}" for message in item_errors]
        warnings += item_warnings
        if clean is None:
            continue
        if software_key(clean) in seen:
            errors.append(f"software {number}: {clean['product']} is listed twice")
            continue
        seen.add(software_key(clean))
        software.append(clean)
    if details["name"]:
        query = select(Asset.id).where(Asset.org_id == org_id, func.lower(Asset.name) == details["name"].lower())
        if asset_id:
            query = query.where(Asset.id != asset_id)
        if db.scalar(query):
            errors.append(f"an asset named \"{details['name']}\" already exists")
    return details, software, errors, warnings


def save_asset(db, org_id, data, asset_id=None, source="manual", owner_unknown=()):
    """Create (asset_id None) or update an asset. Returns (asset details or None, errors, warnings).

    Editing keeps the asset's original source label: a self-reported asset stays self-reported.
    owner_unknown: (vendor, product) pairs, lower case, the owner said "I don't know" the version of.
    """
    asset = None
    if asset_id:
        asset = org_asset(db, org_id, asset_id)
        if asset is None:
            return None, ["asset not found"], []
    details, software, errors, warnings = check(db, org_id, data, asset_id)
    if errors:
        return None, errors, warnings
    if asset is None:
        asset = Asset(id=new_asset_id(), source=source, org_id=org_id)
        db.add(asset)
    for field, value in details.items():
        setattr(asset, field, value)
    asset.software = [get_or_create_software(db, s["vendor"], s["product"], s["version"]) for s in software]
    tag_links(db, asset.id, asset.source, owner_unknown)
    db.commit()
    return asset_details(asset), [], warnings


def delete_asset(db, org_id, asset_id):
    asset = org_asset(db, org_id, asset_id)
    if asset is None:
        return False
    db.delete(asset)
    db.commit()
    return True
