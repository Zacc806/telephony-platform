"""initial schema: leads and calls

Revision ID: e3f1a2b4c5d6
Revises:
Create Date: 2026-06-18 09:00:00.000000

This is the base migration. It creates the core ``leads`` and ``calls`` tables
and their enum types (``leadstatus``, ``callresult``, ``calldirection``).
Earlier deploys created these tables out-of-band (Base.metadata.create_all /
manual SQL), which is why the original migration chain started at
``tracking_numbers`` and merely *altered* leads/calls. This migration captures
that base schema so ``alembic upgrade head`` builds a working database from an
empty one.

SQLAlchemy stores Python enum *member names*, so the enum labels below are the
upper-case names (e.g. ``NEW``), matching the ORM models and the later
transition migration which reuses ``leadstatus``/``callresult`` via checkfirst.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'e3f1a2b4c5d6'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


leadstatus = postgresql.ENUM(
    'NEW', 'IN_PROGRESS', 'SCHEDULED', 'ANSWERED',
    'MEETING', 'REJECTED', 'UNAVAILABLE', 'MESSENGER',
    name='leadstatus', create_type=False,
)
callresult = postgresql.ENUM(
    'ANSWERED', 'NO_ANSWER', 'BUSY', 'FAILED', 'DROPPED',
    name='callresult', create_type=False,
)
calldirection = postgresql.ENUM(
    'INBOUND', 'OUTBOUND',
    name='calldirection', create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    leadstatus.create(bind, checkfirst=True)
    callresult.create(bind, checkfirst=True)
    calldirection.create(bind, checkfirst=True)

    op.create_table(
        'leads',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('phone', sa.String(length=20), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=True),
        sa.Column('source', sa.String(length=50), nullable=True),
        sa.Column('source_number', sa.String(length=20), nullable=True),
        sa.Column('status', leadstatus, nullable=False, server_default='NEW'),
        sa.Column('attempt_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('assigned_manager_id', sa.String(length=50), nullable=True),
        sa.Column('bitrix_id', sa.String(length=50), nullable=True),
        sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('reject_reason', sa.Text(), nullable=True),
        sa.Column('is_duplicate', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_leads_phone'), 'leads', ['phone'], unique=True)
    op.create_index(op.f('ix_leads_status'), 'leads', ['status'])

    op.create_table(
        'calls',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('lead_id', sa.Integer(), nullable=False),
        sa.Column('manager_id', sa.String(length=50), nullable=True),
        sa.Column('direction', calldirection, nullable=False),
        sa.Column('result', callresult, nullable=True),
        sa.Column('duration_seconds', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('recording_path', sa.String(length=255), nullable=True),
        sa.Column('asterisk_unique_id', sa.String(length=50), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['lead_id'], ['leads.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_calls_lead_id'), 'calls', ['lead_id'])
    op.create_index(op.f('ix_calls_asterisk_unique_id'), 'calls', ['asterisk_unique_id'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_calls_asterisk_unique_id'), table_name='calls')
    op.drop_index(op.f('ix_calls_lead_id'), table_name='calls')
    op.drop_table('calls')

    op.drop_index(op.f('ix_leads_status'), table_name='leads')
    op.drop_index(op.f('ix_leads_phone'), table_name='leads')
    op.drop_table('leads')

    bind = op.get_bind()
    calldirection.drop(bind, checkfirst=True)
    callresult.drop(bind, checkfirst=True)
    leadstatus.drop(bind, checkfirst=True)
