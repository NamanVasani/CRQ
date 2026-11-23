"""feed_status table: per threat-data source, last try, last success, status and error.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-23

S1-T9 (bugs R05, R10). Starts empty; the first refresh fills one row per source (epss, kev, nvd).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'feed_status',
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('attempted_at', sa.String(), nullable=True),
        sa.Column('last_success_at', sa.String(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('source'),
    )


def downgrade() -> None:
    op.drop_table('feed_status')
