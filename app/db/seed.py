"""Create missing tables and load assets.json into an empty database."""
import json
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import LOGGER_NAME, ROOT
from app.db.models import Asset, Base
from app.db.session import engine

log = logging.getLogger(LOGGER_NAME)


def seed_assets():
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        if db.scalar(select(Asset.id).limit(1)):
            return
        for item in json.loads((ROOT / "assets.json").read_text()):
            stack = item.pop("software_stack")
            db.add(Asset(**item, software_stack=json.dumps(stack)))
        db.commit()
        log.info("Seeded Evergreen Infotech Solutions asset registry")
