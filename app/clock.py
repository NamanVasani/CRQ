"""Time helper used across the app."""
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc).isoformat()
