"""Each user's language for explanations (S8-T5): en (English), hi (Hindi) or gu (Gujarati).

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-29

users.language: a new column; everyone starts with "en" (as before). downgrade() drops it
(everyone goes back to English; nothing else changes).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0019'
down_revision: Union[str, Sequence[str], None] = '0018'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('language', sa.String(), nullable=False, server_default='en'))


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('language')
