"""A vuln_ranges table stores which versions each CVE affects (S3-T3).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-27

Filled from NVD (CPE match rules) and OSV.dev (ecosystem ranges) by the daily refresh. New table
only; no existing data changes. downgrade() drops it.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'vuln_ranges',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('cve_id', sa.String(), nullable=False),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('record_id', sa.String(), nullable=False),
        sa.Column('product', sa.String(), nullable=False),
        sa.Column('version_exact', sa.String(), nullable=True),
        sa.Column('version_start', sa.String(), nullable=True),
        sa.Column('start_including', sa.Boolean(), nullable=False),
        sa.Column('version_end', sa.String(), nullable=True),
        sa.Column('end_including', sa.Boolean(), nullable=False),
        sa.Column('all_versions', sa.Boolean(), nullable=False),
        sa.Column('condition', sa.Text(), nullable=True),
        sa.Column('data_date', sa.String(), nullable=True),
        sa.Column('loaded_at', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('vuln_ranges', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_vuln_ranges_cve_id'), ['cve_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_vuln_ranges_product'), ['product'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('vuln_ranges', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_vuln_ranges_product'))
        batch_op.drop_index(batch_op.f('ix_vuln_ranges_cve_id'))
    op.drop_table('vuln_ranges')
