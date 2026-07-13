"""add accuracy_snapshots table

Revision ID: b4f1a2c3e5d6
Revises: 7b3e9c5d1a8f
Create Date: 2026-05-31 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b4f1a2c3e5d6'
down_revision: Union[str, Sequence[str], None] = '7b3e9c5d1a8f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'accuracy_snapshots',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
        sa.Column('run_id', sa.Integer(), sa.ForeignKey('runs.id'), nullable=True),
        sa.Column('snapshot_date', sa.TIMESTAMP(), nullable=True),
        sa.Column('filename', sa.String(length=500), nullable=True),
        sa.Column('total_items', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('green_count', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('green_changed', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('yellow_count', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('yellow_changed', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('accuracy_pct', sa.Float(), nullable=True),
        sa.Column('is_manual', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.func.now(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('accuracy_snapshots_run_id_idx', 'accuracy_snapshots', ['run_id'], unique=True)


def downgrade() -> None:
    op.drop_index('accuracy_snapshots_run_id_idx', table_name='accuracy_snapshots')
    op.drop_table('accuracy_snapshots')
