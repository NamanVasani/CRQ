"""baseline schema

Matches the tables the original demo created with Base.metadata.create_all
(assets: 16 columns, cve_intel: 6 columns). Existing databases created by the demo
are stamped at this revision instead of being re-created (see app/db/migrate.py).

Revision ID: 0001
Revises: 
Create Date: 2026-11-22 23:02:37.003638

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('assets',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('asset_type', sa.String(), nullable=False),
    sa.Column('criticality_tier', sa.String(), nullable=False),
    sa.Column('business_impact_usd', sa.Float(), nullable=False),
    sa.Column('internet_facing', sa.Boolean(), nullable=False),
    sa.Column('software_stack', sa.Text(), nullable=False),
    sa.Column('ale', sa.Float(), nullable=False),
    sa.Column('p50', sa.Float(), nullable=False),
    sa.Column('p95', sa.Float(), nullable=False),
    sa.Column('tef', sa.Float(), nullable=False),
    sa.Column('vulnerability', sa.Float(), nullable=False),
    sa.Column('lef', sa.Float(), nullable=False),
    sa.Column('exceedance_curve', sa.Text(), nullable=False),
    sa.Column('flags', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.String(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('cve_intel',
    sa.Column('cve_id', sa.String(), nullable=False),
    sa.Column('epss', sa.Float(), nullable=False),
    sa.Column('cvss', sa.Float(), nullable=False),
    sa.Column('kev', sa.Boolean(), nullable=False),
    sa.Column('kev_date_added', sa.String(), nullable=False),
    sa.Column('updated_at', sa.String(), nullable=False),
    sa.PrimaryKeyConstraint('cve_id')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('cve_intel')
    op.drop_table('assets')
