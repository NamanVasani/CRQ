"""Organisations and roles (S7-T2).

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-28

- New tables: orgs, memberships (user + org + role: owner / analyst / viewer) and invites (a
  one-time code, stored only as its SHA-256, that lets one person join one org with one role).
- Organisation 1 is created for the data that already exists, named after the demo company. Every
  existing asset, snapshot and setting belongs to it, and every existing account becomes its owner.
- assets.org_id and assessments.org_id (plain ALTER TABLE ADD COLUMN, so the frozen-snapshot
  triggers of 0011 stay and no snapshot row is rewritten). user_sessions.org_id = the org the
  browser is looking at.
- risk_settings gets org_id in its key: each org has its own scenario and control choices.

downgrade() removes all of this. Data of organisations other than 1 would then be mixed with
organisation 1's, so only run it on a copy.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0013'
down_revision: Union[str, Sequence[str], None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FIRST_ORG_NAME = "Evergreen Infotech Solutions"


def upgrade() -> None:
    op.create_table(
        'orgs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'memberships',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('org_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(), nullable=False),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['org_id'], ['orgs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'org_id', name='uq_memberships_user_org'),
    )
    op.create_table(
        'invites',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('org_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(), nullable=False),
        sa.Column('code_hash', sa.String(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.Column('expires_at', sa.String(), nullable=False),
        sa.Column('used_at', sa.String(), nullable=True),
        sa.Column('used_by', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['org_id'], ['orgs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code_hash', name='uq_invites_code_hash'),
    )
    now = "strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')"
    op.execute(sa.text(f"INSERT INTO orgs (id, name, created_at) VALUES (1, :name, {now})").bindparams(name=FIRST_ORG_NAME))
    op.execute(f"INSERT INTO memberships (user_id, org_id, role, created_at) SELECT id, 1, 'owner', {now} FROM users")

    # ADD COLUMN only: no table rebuild, so assessments keep their rows and their triggers.
    op.add_column('assets', sa.Column('org_id', sa.Integer(), nullable=False, server_default='1'))
    op.create_index('ix_assets_org_id', 'assets', ['org_id'])
    op.add_column('assessments', sa.Column('org_id', sa.Integer(), nullable=False, server_default='1'))
    op.create_index('ix_assessments_org_id', 'assessments', ['org_id'])
    op.add_column('user_sessions', sa.Column('org_id', sa.Integer(), nullable=True))

    # risk_settings: the key becomes (org_id, key).
    op.create_table(
        'risk_settings_new',
        sa.Column('org_id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(), nullable=False),
        sa.Column('value', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('org_id', 'key'),
    )
    op.execute("INSERT INTO risk_settings_new (org_id, key, value, updated_at) SELECT 1, key, value, updated_at FROM risk_settings")
    op.drop_table('risk_settings')
    op.rename_table('risk_settings_new', 'risk_settings')


def downgrade() -> None:
    op.create_table(
        'risk_settings_old',
        sa.Column('key', sa.String(), nullable=False),
        sa.Column('value', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.String(), nullable=False),
        sa.PrimaryKeyConstraint('key'),
    )
    op.execute("INSERT INTO risk_settings_old (key, value, updated_at) SELECT key, value, updated_at FROM risk_settings WHERE org_id = 1")
    op.drop_table('risk_settings')
    op.rename_table('risk_settings_old', 'risk_settings')

    # DROP COLUMN (SQLite 3.35+) rewrites the table in place; triggers are kept and not fired.
    op.drop_index('ix_assessments_org_id', table_name='assessments')
    op.execute("ALTER TABLE assessments DROP COLUMN org_id")
    op.drop_index('ix_assets_org_id', table_name='assets')
    op.execute("ALTER TABLE assets DROP COLUMN org_id")
    op.execute("ALTER TABLE user_sessions DROP COLUMN org_id")
    op.drop_table('invites')
    op.drop_table('memberships')
    op.drop_table('orgs')
