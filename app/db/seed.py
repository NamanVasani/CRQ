"""Bring the schema up to date (Alembic migrations) and load assets.json into an empty database."""
import json
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import LOGGER_NAME, ROOT
from app.db.migrate import run_migrations
from app.db.models import Asset
from app.db.session import engine
from app.inventory.store import get_or_create_software, tag_links

log = logging.getLogger(LOGGER_NAME)


def seed_assets():
    run_migrations(engine.url.render_as_string(hide_password=False))
    with Session(engine) as db:
        if db.scalar(select(Asset.id).limit(1)):
            return
        for item in json.loads((ROOT / "assets.json").read_text()):
            software = item.pop("software")
            asset = Asset(org_id=1, **item)   # S7-T2: the demo data belongs to organisation 1
            asset.software = [
                get_or_create_software(db, s["vendor"], s["product"], s["version"], s["cve_ids"]) for s in software
            ]
            db.add(asset)
            db.flush()   # so the next asset finds software rows created by this one
            tag_links(db, asset.id, asset.source or "imported")
        db.commit()
        log.info("Seeded Evergreen Infotech Solutions asset registry")
