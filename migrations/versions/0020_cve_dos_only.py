"""Denial-of-service-only CVEs (deep test, Dec 2026).

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-16

cve_intel.dos_only: True when a CVE only knocks a system over (CVSS C:N/I:N/A:H), False when it can lead to a
break-in, NULL when not checked yet (filled in by the next recalculation). downgrade() drops it.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0020'
down_revision: Union[str, Sequence[str], None] = '0019'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cve_intel', sa.Column('dos_only', sa.Boolean(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('cve_intel', schema=None) as batch_op:
        batch_op.drop_column('dos_only')
