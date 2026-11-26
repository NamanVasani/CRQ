"""Software links get a data source, a version status and a catalogue flag.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-26

S2-T6. Before: asset_software only said which software is on which asset; the data source lived on
the asset, and a blank version could not be told apart from "the owner said they don't know".
After, each link has:
- source: imported / manual / self-reported, copied from its asset,
- version_status: "known" when the software has a version, otherwise "missing" (the old data never
  recorded an explicit "I don't know", so nothing is guessed),
- in_catalogue: whether vendor + product is in app/inventory/catalogue.json.

Every existing link is kept. downgrade() drops the three columns.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    from app.inventory.catalogue import find

    with op.batch_alter_table('asset_software', schema=None) as batch_op:
        batch_op.add_column(sa.Column('source', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('version_status', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('in_catalogue', sa.Boolean(), nullable=True))

    conn = op.get_bind()
    rows = conn.execute(sa.text(
        "SELECT l.asset_id, l.software_id, a.source, s.vendor, s.product, s.version FROM asset_software l "
        "JOIN assets a ON a.id = l.asset_id JOIN software s ON s.id = l.software_id"
    )).all()
    for asset_id, software_id, source, vendor, product, version in rows:
        conn.execute(sa.text(
            "UPDATE asset_software SET source = :source, version_status = :status, in_catalogue = :listed "
            "WHERE asset_id = :asset AND software_id = :software"
        ), {"source": source or "imported", "status": "known" if version is not None else "missing",
            "listed": find(vendor, product) is not None, "asset": asset_id, "software": software_id})


def downgrade() -> None:
    with op.batch_alter_table('asset_software', schema=None) as batch_op:
        batch_op.drop_column('in_catalogue')
        batch_op.drop_column('version_status')
        batch_op.drop_column('source')
