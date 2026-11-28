"""The audit log (S7-T8): every edit and import is recorded: who, what, when.

record() ADDS one entry in its own transaction, after the change it describes has been saved. There
is no function to change or delete entries, and the database refuses both (migration 0014).
Entries belong to one organisation; each org reads only its own log (GET /api/audit).
"""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.db.models import AuditEntry
from app.db.session import engine

MAX_DETAIL = 20_000


def record(scope, action, target="", detail=None, org_id=None):
    """scope: app.auth.scope.Scope (or anything with user_id, email, org_id)."""
    text = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True, default=str)[:MAX_DETAIL]
    with Session(engine) as db:
        db.add(AuditEntry(created_at=utcnow(), org_id=org_id if org_id is not None else scope.org_id,
                          user_id=scope.user_id, user_email=scope.email, action=action, target=str(target)[:500], detail=text))
        db.commit()


def changes(before, after):
    """{field: [old, new]} for the fields that differ (for "asset edited" entries)."""
    keys = sorted(set(before or {}) | set(after or {}))
    return {key: [(before or {}).get(key), (after or {}).get(key)] for key in keys if (before or {}).get(key) != (after or {}).get(key)}


def entries(org_id, limit=200, before_id=None):
    with Session(engine) as db:
        query = select(AuditEntry).where(AuditEntry.org_id == org_id)
        if before_id:
            query = query.where(AuditEntry.id < before_id)
        rows = db.scalars(query.order_by(AuditEntry.id.desc()).limit(limit)).all()
        return [{"id": r.id, "at": r.created_at, "user": r.user_email, "action": r.action, "target": r.target,
                 "detail": json.loads(r.detail)} for r in rows]
