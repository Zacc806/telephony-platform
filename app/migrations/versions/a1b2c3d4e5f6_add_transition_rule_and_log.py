"""add transition_rule and lead_transition_log

Revision ID: a1b2c3d4e5f6
Revises: d8ad4a77ffee
Create Date: 2026-06-15 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = 'd8ad4a77ffee'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Enum types. leadstatus/callresult already exist (created with the leads/calls
# tables); reuse them via checkfirst so this migration runs in any environment.
# SQLAlchemy stores enum *member names*, so labels are the upper-case names.
leadstatus = postgresql.ENUM(
    'NEW', 'IN_PROGRESS', 'SCHEDULED', 'ANSWERED',
    'MEETING', 'REJECTED', 'UNAVAILABLE', 'MESSENGER',
    name='leadstatus', create_type=False,
)
callresult = postgresql.ENUM(
    'ANSWERED', 'NO_ANSWER', 'BUSY', 'FAILED', 'DROPPED',
    name='callresult', create_type=False,
)
triggertype = postgresql.ENUM(
    'CALL_RESULT', 'MANUAL', 'INBOUND', 'SCAN', 'REACTIVATION',
    name='triggertype', create_type=False,
)
delaystrategy = postgresql.ENUM(
    'NONE', 'FIXED', 'REGIMEN',
    name='delaystrategy', create_type=False,
)
funnelstage = postgresql.ENUM(
    'R0', 'R1', 'R2', 'R3', 'R4', 'R5', 'R6',
    'R7', 'R8', 'R9', 'R10', 'R11', 'R12', 'R13',
    name='funnelstage', create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    leadstatus.create(bind, checkfirst=True)
    callresult.create(bind, checkfirst=True)
    triggertype.create(bind, checkfirst=True)
    delaystrategy.create(bind, checkfirst=True)
    funnelstage.create(bind, checkfirst=True)

    # Add the funnel stage to existing leads (default R0 = Новая заявка).
    op.add_column(
        'leads',
        sa.Column('funnel_stage', funnelstage, nullable=False, server_default='R0'),
    )
    op.create_index(op.f('ix_leads_funnel_stage'), 'leads', ['funnel_stage'])

    op.create_table(
        'transition_rule',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('trigger_type', triggertype, nullable=False),
        sa.Column('from_status', leadstatus, nullable=True),
        sa.Column('from_funnel_stage', funnelstage, nullable=True),
        sa.Column('call_result', callresult, nullable=True),
        sa.Column('attempt_min', sa.Integer(), nullable=True),
        sa.Column('attempt_max', sa.Integer(), nullable=True),
        sa.Column('to_status', leadstatus, nullable=True),
        sa.Column('to_funnel_stage', funnelstage, nullable=True),
        sa.Column('actions', sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column('delay_strategy', delaystrategy, nullable=False, server_default='NONE'),
        sa.Column('fixed_delay_seconds', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('increments_attempt', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('priority', sa.Integer(), nullable=False, server_default='100'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_transition_rule_name'), 'transition_rule', ['name'], unique=True)
    op.create_index(op.f('ix_transition_rule_trigger_type'), 'transition_rule', ['trigger_type'])
    op.create_index(op.f('ix_transition_rule_from_status'), 'transition_rule', ['from_status'])
    op.create_index(op.f('ix_transition_rule_from_funnel_stage'), 'transition_rule', ['from_funnel_stage'])
    op.create_index(op.f('ix_transition_rule_priority'), 'transition_rule', ['priority'])
    op.create_index(op.f('ix_transition_rule_is_active'), 'transition_rule', ['is_active'])

    op.create_table(
        'lead_transition_log',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('lead_id', sa.Integer(), nullable=False),
        sa.Column('from_status', leadstatus, nullable=True),
        sa.Column('to_status', leadstatus, nullable=True),
        sa.Column('from_funnel_stage', funnelstage, nullable=True),
        sa.Column('to_funnel_stage', funnelstage, nullable=True),
        sa.Column('trigger_type', triggertype, nullable=False),
        sa.Column('rule_id', sa.Integer(), nullable=True),
        sa.Column('call_id', sa.Integer(), nullable=True),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['lead_id'], ['leads.id']),
        sa.ForeignKeyConstraint(['rule_id'], ['transition_rule.id']),
        sa.ForeignKeyConstraint(['call_id'], ['calls.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_lead_transition_log_lead_id'), 'lead_transition_log', ['lead_id'])
    op.create_index(op.f('ix_lead_transition_log_call_id'), 'lead_transition_log', ['call_id'])
    op.create_index(op.f('ix_lead_transition_log_created_at'), 'lead_transition_log', ['created_at'])


def downgrade() -> None:
    op.drop_index(op.f('ix_lead_transition_log_created_at'), table_name='lead_transition_log')
    op.drop_index(op.f('ix_lead_transition_log_call_id'), table_name='lead_transition_log')
    op.drop_index(op.f('ix_lead_transition_log_lead_id'), table_name='lead_transition_log')
    op.drop_table('lead_transition_log')

    op.drop_index(op.f('ix_transition_rule_is_active'), table_name='transition_rule')
    op.drop_index(op.f('ix_transition_rule_priority'), table_name='transition_rule')
    op.drop_index(op.f('ix_transition_rule_from_funnel_stage'), table_name='transition_rule')
    op.drop_index(op.f('ix_transition_rule_from_status'), table_name='transition_rule')
    op.drop_index(op.f('ix_transition_rule_trigger_type'), table_name='transition_rule')
    op.drop_index(op.f('ix_transition_rule_name'), table_name='transition_rule')
    op.drop_table('transition_rule')

    op.drop_index(op.f('ix_leads_funnel_stage'), table_name='leads')
    op.drop_column('leads', 'funnel_stage')

    bind = op.get_bind()
    # Only drop the enum types this migration introduced.
    funnelstage.drop(bind, checkfirst=True)
    delaystrategy.drop(bind, checkfirst=True)
    triggertype.drop(bind, checkfirst=True)
