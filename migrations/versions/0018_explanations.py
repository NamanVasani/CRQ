"""Plain-words explanations cache (S8-T3).

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29

explanations: one row per (organisation, asset, CVE, language, model, facts). key = SHA-256 of all of
these plus the prompt version, so when any number changes (a new refresh), a new explanation is made
and the old one is never shown for new numbers. source = "ai" (local model, numbers checked) or
"template" (the AI text was rejected). facts = the exact inputs, with their sources, as JSON.
It starts empty. downgrade() drops it (explanations are re-made on demand; nothing else is lost).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0018'
down_revision: Union[str, Sequence[str], None] = '0017'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'explanations',
        sa.Column('key', sa.String(), nullable=False),
        sa.Column('org_id', sa.Integer(), nullable=False),
        sa.Column('asset_id', sa.String(), nullable=False),
        sa.Column('cve_id', sa.String(), nullable=False),
        sa.Column('language', sa.String(), nullable=False),
        sa.Column('model', sa.String(), nullable=False),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('facts', sa.Text(), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('key'),
    )
    with op.batch_alter_table('explanations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_explanations_org_id'), ['org_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('explanations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_explanations_org_id'))
    op.drop_table('explanations')
