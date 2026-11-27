"""User choices for the risk engine: scenario overrides now, controls later (S4-T2).

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-27

A new, empty risk_settings table (key -> JSON text). Empty means "use the labelled defaults", so
no result changes until the user overrides something. downgrade() drops it.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0010'
down_revision: Union[str, Sequence[str], None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'risk_settings',
        sa.Column('key', sa.String(), nullable=False),
        sa.Column('value', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('key'),
    )


def downgrade() -> None:
    op.drop_table('risk_settings')
