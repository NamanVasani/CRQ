"""S2-T5: the data-quality panel's numbers match known fixtures."""
from sqlalchemy.orm import Session

import app.api.inventory as inventory_api
from app.db.models import Asset
from app.inventory.quality import inventory_quality
from app.inventory.store import get_or_create_software
from tests.fake_request import OWNER


def add(db, asset_id, loss=True, software=(), source="manual"):
    asset = Asset(org_id=1, id=asset_id, name=asset_id, asset_type="server", criticality_tier="high", internet_facing=False,
                  source=source, **({"loss_low_inr": 1, "loss_likely_inr": 2, "loss_high_inr": 3} if loss else {}))
    asset.software = [get_or_create_software(db, "", product, version) for product, version in software]
    db.add(asset)
    db.flush()


def test_quality_seed_inventory_is_fully_covered(stored_db):
    q = inventory_api.quality(OWNER)
    assert q["coverage_percent"] == 100 and q["assets"] == q["complete_assets"] == 11
    assert q["software_items"] == 12
    assert (q["software_without_version"], q["assets_without_loss_estimate"], q["self_reported_assets"]) == (0, 0, 0)
    assert q["todo"] == [] and q["todo_total"] == 0


def test_quality_numbers_match_a_known_inventory(stored_db):
    with Session(stored_db) as db:
        add(db, "Q-1", loss=False, software=[("Tally", None)], source="self-reported")   # no loss, no version
        add(db, "Q-2", software=[("WordPress", None), ("PHP", None), ("Nginx", "1.24")])  # 2 versions missing
        add(db, "Q-3", loss=False)                                                       # nothing at all
        add(db, "Q-4", software=[("Ubuntu", "22.04")], source="self-reported")           # complete, self-reported
        db.commit()
        q = inventory_quality(db, 1)
    assert q["assets"] == 15 and q["complete_assets"] == 12
    assert q["coverage_percent"] == 80          # 12 / 15
    assert q["software_items"] == 12 + 1 + 3 + 1
    assert q["software_without_version"] == 3
    assert q["assets_without_loss_estimate"] == 2
    assert q["assets_without_software"] == 1
    assert q["self_reported_assets"] == 2
    assert q["todo"] == [
        {"asset_id": "Q-1", "asset_name": "Q-1", "needs": ["a loss estimate", "the version of Tally"]},
        {"asset_id": "Q-2", "asset_name": "Q-2", "needs": ["the version of WordPress, PHP"]},
        {"asset_id": "Q-3", "asset_name": "Q-3", "needs": ["a loss estimate", "its software"]},
    ]


def test_quality_empty_inventory_is_zero_not_an_error(stored_db):
    with Session(stored_db) as db:
        for asset in db.query(Asset).all():
            db.delete(asset)
        db.commit()
        q = inventory_quality(db, 1)
    assert q["coverage_percent"] == 0 and q["assets"] == 0


def test_quality_todo_list_is_capped_but_total_is_honest(stored_db):
    with Session(stored_db) as db:
        for i in range(12):
            add(db, f"Gap-{i:02d}", loss=False)
        db.commit()
        q = inventory_quality(db, 1)
    assert len(q["todo"]) == 8 and q["todo_total"] == 12
    assert q["coverage_percent"] == round(100 * 11 / 23)
