"""Alert delivery by Telegram and e-mail (S8-T2).

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-29

- alert_channels: where one user wants one org's alerts: "telegram" (a chat id) or "email" (their
  log-in address). One row per user, org and channel. No tokens or keys are stored here: the bot token
  and the e-mail key live only in .env.
- alert_deliveries: one row per alert per channel, written BEFORE sending. The unique key
  (alert_id, channel_id) means an alert can't be sent twice to the same place, however often the job runs.
Both start empty. downgrade() drops them (people must choose their channels again).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0017'
down_revision: Union[str, Sequence[str], None] = '0016'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'alert_channels',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('org_id', sa.Integer(), nullable=False),
        sa.Column('channel', sa.String(), nullable=False),
        sa.Column('destination', sa.String(), nullable=False),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'org_id', 'channel', name='uq_alert_channels_user_org_channel'),
    )
    op.create_table(
        'alert_deliveries',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('alert_id', sa.Integer(), nullable=False),
        sa.Column('channel_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('last_try_at', sa.String(), nullable=False),
        sa.Column('sent_at', sa.String(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['alert_id'], ['alerts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['channel_id'], ['alert_channels.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('alert_id', 'channel_id', name='uq_alert_deliveries_alert_channel'),
    )


def downgrade() -> None:
    op.drop_table('alert_deliveries')
    op.drop_table('alert_channels')
