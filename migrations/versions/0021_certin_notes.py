"""CERT-In vulnerability notes (Dec 2026).

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-17

certin_notes: one row per CERT-In note (CIVN-YYYY-NNNN) read by the nightly refresh (app.intel.certin).
downgrade() drops the table.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0021'
down_revision: Union[str, Sequence[str], None] = '0020'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'certin_notes',
        sa.Column('civn_id', sa.String(), primary_key=True),
        sa.Column('issued', sa.String(), nullable=False, server_default=''),
        sa.Column('title', sa.String(), nullable=False, server_default=''),
        sa.Column('severity', sa.String(), nullable=False, server_default=''),
        sa.Column('affected', sa.Text(), nullable=False, server_default='[]'),
        sa.Column('cves', sa.Text(), nullable=False, server_default='[]'),
        sa.Column('overview', sa.Text(), nullable=False, server_default=''),
        sa.Column('solution', sa.Text(), nullable=False, server_default=''),
        sa.Column('solution_url', sa.String(), nullable=False, server_default=''),
        sa.Column('url', sa.String(), nullable=False, server_default=''),
        sa.Column('fetched_at', sa.String(), nullable=False, server_default=''),
    )
    op.create_index('ix_certin_notes_issued', 'certin_notes', ['issued'])


def downgrade() -> None:
    op.drop_index('ix_certin_notes_issued', table_name='certin_notes')
    op.drop_table('certin_notes')
