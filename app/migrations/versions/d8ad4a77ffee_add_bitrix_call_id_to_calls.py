"""add bitrix_call_id to calls

Revision ID: d8ad4a77ffee
Revises: 2b12d41ec11d
Create Date: 2026-05-16 12:57:27.981359

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'd8ad4a77ffee'
down_revision: Union[str, Sequence[str], None] = '2b12d41ec11d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('calls', sa.Column('bitrix_call_id', sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column('calls', 'bitrix_call_id')
