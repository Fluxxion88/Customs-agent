"""add group_reliability table

Revision ID: f1e2d3c4b5a6
Revises: b4f1a2c3e5d6
Create Date: 2026-06-23 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1e2d3c4b5a6'
down_revision: Union[str, Sequence[str], None] = 'b4f1a2c3e5d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'group_reliability',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
        sa.Column('position', sa.String(length=4), nullable=False),
        sa.Column('code_base', sa.String(length=10), nullable=False),
        sa.Column('green_total', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('green_changed', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('survival_rate', sa.Float(), nullable=True),
        sa.Column('verdict', sa.String(length=10), nullable=True),
        sa.Column('sample_size', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated_at', sa.TIMESTAMP(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('position', 'code_base', name='uq_group_reliability_pos_cb'),
    )
    op.create_index('group_reliability_pos_cb_idx', 'group_reliability', ['position', 'code_base'])


def downgrade() -> None:
    op.drop_index('group_reliability_pos_cb_idx', table_name='group_reliability')
    op.drop_table('group_reliability')
