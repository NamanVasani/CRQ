"""Data-quality panel (S2-T5): how complete the inventory is, and what to fill in next.

An asset is COMPLETE when it has a loss estimate, at least one software item, and a version for
every software item. Coverage % = complete assets / all assets. Self-reported assets count as
complete if those facts are filled in, but are shown separately because they are the owner's guess.
(Unconfirmed CVE matches join this panel in Stage 3, when automatic matching arrives.)
"""
from sqlalchemy import func, select

from app.db.models import Asset

MAX_TODO = 8


def inventory_quality(db):
    assets = db.scalars(select(Asset).order_by(func.lower(Asset.name))).all()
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
    return {
        "coverage_percent": round(100 * complete / len(assets)) if assets else 0,
        "assets": len(assets),
        "complete_assets": complete,
        "software_items": software_items,
        "software_without_version": without_version,
        "assets_without_loss_estimate": without_loss,
        "assets_without_software": without_software,
        "self_reported_assets": self_reported,
        "todo": todo[:MAX_TODO],
        "todo_total": len(todo),
    }
