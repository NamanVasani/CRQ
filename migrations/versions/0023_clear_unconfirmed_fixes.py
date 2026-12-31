"""Updates ticked off without a new version stop counting (mark-done-confirm-version, Dec 2026).

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-31

Before, "Mark done" on an update task put its CVEs in assets.fixed_cves and the ₹ risk dropped even when nothing was
updated. Now only a confirmed new version lowers the risk, so the saved list is emptied: those weaknesses count
again and the Action Plan shows those tasks open with "Confirm the new version to count this fix" (their done mark is
kept for that note). The stored ₹ figures are recalculated once at start-up (ENGINE_SEEDS "3").
downgrade() changes nothing (the old ticks were not real fixes).
"""
from typing import Sequence, Union

from alembic import op

revision: str = '0023'
down_revision: Union[str, Sequence[str], None] = '0022'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE assets SET fixed_cves = '[]' WHERE fixed_cves IS NOT NULL AND fixed_cves != '[]'")


def downgrade() -> None:
    pass
