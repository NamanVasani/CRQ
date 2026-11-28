"""Two-factor log-in with an authenticator app (S7-T9).

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-28

- users: four new, empty columns. totp_secret / totp_pending hold the TOTP secret ENCRYPTED with the
  key CRQ_SECRET_KEY from .env (app.auth.secretbox); totp_enabled_at says when 2FA was switched on;
  totp_last_step remembers the newest code used, so a code can't be used twice.
- user_sessions.mfa_pending: 1 while the password is checked but the 6-digit code is not yet given.
  Existing sessions get 0 (fully logged in, as before).
- recovery_codes: a new, empty table with argon2 fingerprints of the one-time recovery codes.
Nobody has 2FA after the upgrade: it stays optional, per person.
downgrade() drops the table and the columns (everyone's 2FA is switched off; logins keep working).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0015'
down_revision: Union[str, Sequence[str], None] = '0014'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('totp_secret', sa.String(), nullable=True))
    op.add_column('users', sa.Column('totp_pending', sa.String(), nullable=True))
    op.add_column('users', sa.Column('totp_enabled_at', sa.String(), nullable=True))
    op.add_column('users', sa.Column('totp_last_step', sa.Integer(), nullable=True))
    op.add_column('user_sessions', sa.Column('mfa_pending', sa.Boolean(), nullable=False, server_default='0'))
    op.create_table(
        'recovery_codes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('code_hash', sa.String(), nullable=False),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.Column('used_at', sa.String(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('recovery_codes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_recovery_codes_user_id'), ['user_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('recovery_codes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_recovery_codes_user_id'))
    op.drop_table('recovery_codes')
    # Half-logged-in sessions would count as fully logged in without the column: end them first.
    op.execute("DELETE FROM user_sessions WHERE mfa_pending = 1")
    with op.batch_alter_table('user_sessions', schema=None) as batch_op:
        batch_op.drop_column('mfa_pending')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('totp_last_step')
        batch_op.drop_column('totp_enabled_at')
        batch_op.drop_column('totp_pending')
        batch_op.drop_column('totp_secret')
