"""KEV diff and alerts (S8-T1).

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-29

- kev_catalog: every CVE CRQ has seen on CISA's Known Exploited Vulnerabilities (KEV) list, with
  CISA's "date added" and when CRQ first saw it. Today's list minus this table = the new entries.
- alerts: one row per organisation per newly listed KEV CVE that matches its findings. The unique
  key (org_id, kind, cve_id) means the same alert can never be created twice for one org.
Both start empty. downgrade() drops them (the alert history is lost, so only use it on a copy).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0016'
down_revision: Union[str, Sequence[str], None] = '0015'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'kev_catalog',
        sa.Column('cve_id', sa.String(), nullable=False),
        sa.Column('date_added', sa.String(), nullable=False),
        sa.Column('first_seen_at', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('cve_id'),
    )
    op.create_table(
        'alerts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('org_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('cve_id', sa.String(), nullable=False),
        sa.Column('title', sa.String(), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('org_id', 'kind', 'cve_id', name='uq_alerts_org_kind_cve'),
    )
    with op.batch_alter_table('alerts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_alerts_org_id'), ['org_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('alerts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_alerts_org_id'))
    op.drop_table('alerts')
    op.drop_table('kev_catalog')
