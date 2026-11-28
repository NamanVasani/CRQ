"""Read and write the user's risk-engine choices (risk_settings table, Stage 4), per organisation (S7-T2)."""
import json

from sqlalchemy import select

from app.clock import utcnow
from app.db.models import RiskSetting


def read_settings(db, org_id, prefix):
    """{key without prefix: value} for every setting of this org whose key starts with prefix."""
    rows = db.scalars(select(RiskSetting).where(RiskSetting.org_id == org_id, RiskSetting.key.startswith(prefix)))
    return {row.key.removeprefix(prefix): json.loads(row.value) for row in rows}


def write_setting(db, org_id, key, value):
    """Store value (JSON-able) under key for this org; None deletes it (back to the default). Does not commit."""
    row = db.get(RiskSetting, (org_id, key))
    if value is None:
        if row is not None:
            db.delete(row)
        return
    row = row or RiskSetting(org_id=org_id, key=key)
    row.value, row.updated_at = json.dumps(value, sort_keys=True), utcnow()
    db.add(row)
