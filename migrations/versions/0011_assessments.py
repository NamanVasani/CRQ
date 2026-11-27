"""Assessments as frozen snapshots (S4-T4).

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-27

A new, empty assessments table. Two SQLite triggers make every saved row permanent: UPDATE and
DELETE are refused by the database itself, not only by the app. downgrade() drops the triggers and
the table (that removes the saved snapshots, so only use it on a copy or before any were saved).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0011'
down_revision: Union[str, Sequence[str], None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'assessments',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.Column('input_hash', sa.String(), nullable=False),
        sa.Column('seed', sa.Integer(), nullable=False),
        sa.Column('iterations', sa.Integer(), nullable=False),
        sa.Column('model_version', sa.String(), nullable=False),
        sa.Column('data_dates', sa.Text(), nullable=False),
        sa.Column('inputs', sa.Text(), nullable=False),
        sa.Column('results', sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('assessments', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_assessments_input_hash'), ['input_hash'], unique=False)
    op.execute("CREATE TRIGGER assessments_no_update BEFORE UPDATE ON assessments "
               "BEGIN SELECT RAISE(ABORT, 'assessments are frozen snapshots'); END")
    op.execute("CREATE TRIGGER assessments_no_delete BEFORE DELETE ON assessments "
               "BEGIN SELECT RAISE(ABORT, 'assessments are frozen snapshots'); END")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS assessments_no_delete")
    op.execute("DROP TRIGGER IF EXISTS assessments_no_update")
    with op.batch_alter_table('assessments', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_assessments_input_hash'))
    op.drop_table('assessments')
