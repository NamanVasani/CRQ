"""CVSS version column; a missing CVSS score is stored as NULL (unknown), not 0.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-23 10:11:39.723273

S1-T8 (bug R04). The old code stored 0.0 whenever NVD gave no score it could read (including
every CVSS v4.0-only record), so a stored 0.0 means "unknown" and becomes NULL. The next
refresh fills in real scores and versions.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('cve_intel', schema=None) as batch_op:
        batch_op.add_column(sa.Column('cvss_version', sa.String(), nullable=True))
        batch_op.alter_column('cvss', existing_type=sa.FLOAT(), nullable=True)
    op.execute("UPDATE cve_intel SET cvss = NULL WHERE cvss = 0")


def downgrade() -> None:
    op.execute("UPDATE cve_intel SET cvss = 0 WHERE cvss IS NULL")
    with op.batch_alter_table('cve_intel', schema=None) as batch_op:
        batch_op.alter_column('cvss', existing_type=sa.FLOAT(), nullable=False)
        batch_op.drop_column('cvss_version')
