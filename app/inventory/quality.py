"""Data-quality panel (S2-T5): how complete the inventory is, and what to fill in next.

An asset is COMPLETE when it has a loss estimate, at least one software item, and a version for
every software item. Coverage % = complete assets / all assets. Self-reported assets count as
complete if those facts are filled in, but are shown separately because they are the owner's guess.
S3-T6 adds "unconfirmed matches": findings labelled possibly_affected or unknown, which a person
should confirm (find the exact version, or check the vendor's advice), and software CRQ can't check.

S2-T6 splits "without a version" into "version unknown" (the owner chose "I don't know") and
"version missing" (left blank), and counts software typed by hand that is not in the catalogue.
"""
from sqlalchemy import func, select

from app.db.models import Asset
from app.intel.findings import UNCONFIRMED, label_counts, software_statuses
from app.inventory.software_rows import list_rows

MAX_TODO = 8


def inventory_quality(db, org_id):
    """The panel for one organisation (S7-T2)."""
    assets = db.scalars(select(Asset).where(Asset.org_id == org_id).order_by(func.lower(Asset.name))).all()
    complete, todo = 0, []
    software_items = without_version = without_loss = without_software = self_reported = 0
    for asset in assets:
        missing_versions = [s.product for s in asset.software if s.version is None]
        no_loss = asset.loss_likely_inr is None
        software_items += len(asset.software)
        without_version += len(missing_versions)
        without_loss += no_loss
        without_software += not asset.software
        self_reported += asset.source == "self-reported"
        if not (no_loss or missing_versions or not asset.software):
            complete += 1
            continue
        needs = []
        if no_loss:
            needs.append("a loss estimate")
        if not asset.software:
            needs.append("its software")
        if missing_versions:
            needs.append("the version of " + ", ".join(missing_versions))
        todo.append({"asset_id": asset.id, "asset_name": asset.name, "needs": needs})
    rows = list_rows(db, org_id)
    unchecked = [row for row in rows if not row["in_catalogue"]]
    return {
        "coverage_percent": round(100 * complete / len(assets)) if assets else 0,
        "assets": len(assets),
        "complete_assets": complete,
        "software_items": software_items,
        "software_without_version": without_version,
        "software_version_unknown": sum(row["version_status"] == "owner_unknown" for row in rows),
        "software_version_missing": sum(row["version_status"] == "missing" for row in rows),
        "software_not_in_catalogue": len(unchecked),
        "not_in_catalogue": [f"{row['product']} on {row['asset_name']}" for row in unchecked[:MAX_TODO]],
        "assets_without_loss_estimate": without_loss,
        "assets_without_software": without_software,
        "self_reported_assets": self_reported,
        "unconfirmed_matches": sum(count for label, count in label_counts(db, org_id).items() if label in UNCONFIRMED),
        "software_not_checked": sum(row["status"] != "checked" for row in software_statuses(db, org_id)),
        "todo": todo[:MAX_TODO],
        "todo_total": len(todo),
    }
