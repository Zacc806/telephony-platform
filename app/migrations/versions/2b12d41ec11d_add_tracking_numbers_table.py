"""add tracking_numbers table

Revision ID: 2b12d41ec11d
Revises: e3f1a2b4c5d6
Create Date: 2026-05-16 12:33:42.743576

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2b12d41ec11d'
down_revision: Union[str, Sequence[str], None] = 'e3f1a2b4c5d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'tracking_numbers',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('phone_number', sa.String(length=20), nullable=False),
        sa.Column('channel', sa.String(length=100), nullable=False),
        sa.Column('description', sa.String(length=255), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_tracking_numbers_phone_number'),
        'tracking_numbers', ['phone_number'], unique=True
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        op.f('ix_tracking_numbers_phone_number'),
        table_name='tracking_numbers'
    )
    op.drop_table('tracking_numbers')
