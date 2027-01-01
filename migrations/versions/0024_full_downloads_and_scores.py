"""Never "safe" without a full check: which products are fully downloaded, and which attack scores are really known.

Revision ID: 0024
Revises: 0023
Create Date: 2027-01-01

- product_downloads (C2): one row per product whose own full NVD list is loaded. It starts empty; at the first start CRQ
  fills it from the NVD copies already saved on this computer (app.intel.lookup.prepare), so nothing that was already
  complete is downloaded again.
- cve_intel.epss_at (C3): when the attack score was last answered. Existing scores above 0 keep their own date; a stored 0
  may only be a placeholder, so it is asked for again.
- product_downloads.cves / unversioned: how many problems NVD lists, and how many of them without naming any version.
- asset_software.checked_key (C4): lets a save re-check only what changed.
- asset_software.exactness (H3): "exact", "branch" ("6.8" may be any 6.8.x) or "other" (another numbering).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0024'
down_revision: Union[str, Sequence[str], None] = '0023'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'product_downloads',
        sa.Column('product', sa.String(), nullable=False),
        sa.Column('loaded_at', sa.String(), nullable=False),
        sa.Column('data_date', sa.String(), nullable=True),
        sa.Column('cves', sa.Integer(), nullable=False),
        sa.Column('unversioned', sa.Integer(), nullable=False, server_default='0'),
        sa.PrimaryKeyConstraint('product'),
    )
    op.add_column('cve_intel', sa.Column('epss_at', sa.String(), nullable=True))
    op.add_column('asset_software', sa.Column('checked_key', sa.String(), nullable=True))
    op.add_column('asset_software', sa.Column('exactness', sa.String(), nullable=True))
    op.execute("UPDATE cve_intel SET epss_at = updated_at WHERE epss > 0 AND updated_at != ''")


def downgrade() -> None:
    with op.batch_alter_table('asset_software') as batch:
        batch.drop_column('exactness')
        batch.drop_column('checked_key')
    with op.batch_alter_table('cve_intel') as batch:
        batch.drop_column('epss_at')
    op.drop_table('product_downloads')
