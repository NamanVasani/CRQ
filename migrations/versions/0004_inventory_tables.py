"""Inventory tables: software, asset_software, and a ₹ loss range on assets.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-26

S2-T1. Before: each asset held its software as a JSON text blob (software_stack) and its loss as
one US-dollar number (business_impact_usd). After:
- software: one row per vendor + product + version, shared by every asset that runs it,
- asset_software: which software is on which asset,
- assets: owner, loss_low_inr / loss_likely_inr / loss_high_inr, source.

Money conversion (decision recorded in docs/evidence/S2/S2-T1-tables.md):
- rate: ₹93.35 per US dollar, the RBI reference rate of 19 Nov 2026, fixed here so this
  migration always gives the same result;
- range: low = 0.25 x, likely = 1 x, high = 2.5 x the converted amount, the same multipliers the
  risk maths already used, so every result is the old result x 93.35 and nothing else changes.

Every existing asset is copied; nothing is lost. downgrade() rebuilds the old columns.
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INR_PER_USD = 93.35
LOW, HIGH = 0.25, 2.5


def upgrade() -> None:
    op.create_table(
        'software',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('vendor', sa.String(), nullable=False),
        sa.Column('product', sa.String(), nullable=False),
        sa.Column('version', sa.String(), nullable=True),
        sa.Column('known_cves', sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('vendor', 'product', 'version', name='uq_software_vendor_product_version'),
    )
    op.create_table(
        'asset_software',
        sa.Column('asset_id', sa.String(), nullable=False),
        sa.Column('software_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['asset_id'], ['assets.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['software_id'], ['software.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('asset_id', 'software_id'),
    )
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('owner', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('loss_low_inr', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('loss_likely_inr', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('loss_high_inr', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('source', sa.String(), server_default='imported', nullable=False))

    conn = op.get_bind()
    software_ids = {}   # (product, version) -> id; the old data has no vendor, so vendor is ""
    for asset_id, usd, stack in conn.execute(sa.text("SELECT id, business_impact_usd, software_stack FROM assets")).all():
        likely = round(float(usd) * INR_PER_USD, 2)
        conn.execute(
            sa.text("UPDATE assets SET loss_low_inr = :low, loss_likely_inr = :likely, loss_high_inr = :high WHERE id = :id"),
            {"low": round(likely * LOW, 2), "likely": likely, "high": round(likely * HIGH, 2), "id": asset_id},
        )
        for item in json.loads(stack or "[]"):
            key = (item["product"].strip(), (item.get("version") or "").strip() or None)
            if key not in software_ids:
                conn.execute(
                    sa.text("INSERT INTO software (vendor, product, version, known_cves) VALUES ('', :product, :version, '[]')"),
                    {"product": key[0], "version": key[1]},
                )
                software_ids[key] = conn.execute(sa.text("SELECT max(id) FROM software")).scalar()
            row_id = software_ids[key]
            # The same product + version on two assets is one software row; its CVE lists are merged.
            old = json.loads(conn.execute(sa.text("SELECT known_cves FROM software WHERE id = :id"), {"id": row_id}).scalar())
            merged = sorted(set(old) | set(item.get("cve_ids", [])))
            conn.execute(sa.text("UPDATE software SET known_cves = :cves WHERE id = :id"), {"cves": json.dumps(merged), "id": row_id})
            conn.execute(
                sa.text("INSERT OR IGNORE INTO asset_software (asset_id, software_id) VALUES (:asset, :software)"),
                {"asset": asset_id, "software": row_id},
            )

    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.drop_column('business_impact_usd')
        batch_op.drop_column('software_stack')


def downgrade() -> None:
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('business_impact_usd', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('software_stack', sa.Text(), nullable=True))

    conn = op.get_bind()
    for asset_id, likely in conn.execute(sa.text("SELECT id, loss_likely_inr FROM assets")).all():
        rows = conn.execute(sa.text(
            "SELECT s.product, s.version, s.known_cves FROM software s "
            "JOIN asset_software l ON l.software_id = s.id WHERE l.asset_id = :id ORDER BY s.id"
        ), {"id": asset_id}).all()
        stack = [{"product": p, "version": v or "", "cve_ids": json.loads(c)} for p, v, c in rows]
        conn.execute(
            sa.text("UPDATE assets SET business_impact_usd = :usd, software_stack = :stack WHERE id = :id"),
            {"usd": round((likely or 0) / INR_PER_USD, 2), "stack": json.dumps(stack), "id": asset_id},
        )

    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.alter_column('business_impact_usd', existing_type=sa.Float(), nullable=False)
        batch_op.alter_column('software_stack', existing_type=sa.Text(), nullable=False)
        batch_op.drop_column('source')
        batch_op.drop_column('loss_high_inr')
        batch_op.drop_column('loss_likely_inr')
        batch_op.drop_column('loss_low_inr')
        batch_op.drop_column('owner')
    op.drop_table('asset_software')
    op.drop_table('software')
