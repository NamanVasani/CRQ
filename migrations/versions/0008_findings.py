"""A findings table: asset x software x CVE -> label + evidence (S3-T6).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-27

Filled by app.intel.findings from vuln_ranges after each refresh or inventory change. New table
only; no existing data changes (the hand-typed known_cves stay as the fallback). downgrade() drops it.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0008'
down_revision: Union[str, Sequence[str], None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'findings',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('asset_id', sa.String(), nullable=False),
        sa.Column('software_id', sa.Integer(), nullable=False),
        sa.Column('cve_id', sa.String(), nullable=False),
        sa.Column('label', sa.String(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('version', sa.String(), nullable=True),
        sa.Column('product', sa.String(), nullable=False),
        sa.Column('name_match', sa.String(), nullable=False),
        sa.Column('ranges', sa.Text(), nullable=False),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('data_date', sa.String(), nullable=True),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['asset_id'], ['assets.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['software_id'], ['software.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('asset_id', 'software_id', 'cve_id', name='uq_findings_asset_software_cve'),
    )
    with op.batch_alter_table('findings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_findings_asset_id'), ['asset_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('findings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_findings_asset_id'))
    op.drop_table('findings')
