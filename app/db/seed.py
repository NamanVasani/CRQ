"""Bring the schema up to date (Alembic migrations) and, in demo mode only, load assets.json into an empty database.

R1-B: a real install starts EMPTY. The fictional Evergreen company (assets.json) is loaded only when DATA_MODE=demo
or CRQ_SEED_DEMO=on (or seed_assets(demo=True), as the tests do). An existing database is never changed: rows that
are already there stay, and nothing is deleted. On an empty real install the first organisation (created by the
migrations with the demo company's name) is called "My business" until the owner names it at sign-up.
"""
import json
import logging
import os

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DATA_MODE, LOGGER_NAME, ROOT
from app.db.migrate import run_migrations
from app.db.models import Asset, Membership, Org
from app.db.session import engine
from app.inventory.store import get_or_create_software, tag_links

log = logging.getLogger(LOGGER_NAME)
DEMO_ORG_NAME = "Evergreen Infotech Solutions"   # migrations/versions/0013: the first organisation's name
EMPTY_ORG_NAME = "My business"


def demo_wanted():
    """True when the fictional demo company should be loaded: DATA_MODE=demo or CRQ_SEED_DEMO=on."""
    return DATA_MODE == "demo" or os.getenv("CRQ_SEED_DEMO", "").strip().lower() in ("1", "on", "yes", "true")


def seed_assets(demo=None):
    """Migrations, then the demo company only when wanted (demo=None: decided by demo_wanted())."""
    run_migrations(engine.url.render_as_string(hide_password=False))
    demo = demo_wanted() if demo is None else demo
    with Session(engine) as db:
        if db.scalar(select(Asset.id).limit(1)):
            return
        if not demo:
            first = db.get(Org, 1)
            nobody = not db.scalar(select(func.count()).select_from(Membership))
            if first is not None and first.name == DEMO_ORG_NAME and nobody:
                first.name = EMPTY_ORG_NAME   # a fresh real install: no fictional company name either
                db.commit()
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
