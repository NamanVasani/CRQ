"""Weaknesses marked fixed in the Action Plan (fix-8, Dec 2026).

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-17

assets.fixed_cves: JSON list of CVE IDs the owner marked fixed ("Mark done" on an update task). They stop counting in
the risk, so the Dashboard drops by exactly the ₹ the Action Plan promised. downgrade() drops the column.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0022'
down_revision: Union[str, Sequence[str], None] = '0021'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('assets') as batch:
        batch.add_column(sa.Column('fixed_cves', sa.Text(), nullable=False, server_default='[]'))


def downgrade() -> None:
    with op.batch_alter_table('assets') as batch:
        batch.drop_column('fixed_cves')
