"""The user's own λ (yearly attack rate) per asset (S4-T1).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-27

Two new, empty (NULL) columns on assets: lambda_override and lambda_override_reason. NULL means
"use the λ rule"; no existing value changes. downgrade() drops them again.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lambda_override', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('lambda_override_reason', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.drop_column('lambda_override_reason')
        batch_op.drop_column('lambda_override')
