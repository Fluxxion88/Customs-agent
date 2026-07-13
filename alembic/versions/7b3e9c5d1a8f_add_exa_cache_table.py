"""add exa_cache table

Revision ID: 7b3e9c5d1a8f
Revises: 4e7cb44d35a6
Create Date: 2026-05-14 18:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7b3e9c5d1a8f'
down_revision: Union[str, Sequence[str], None] = '4e7cb44d35a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'exa_cache',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
        sa.Column('cache_key', sa.String(length=64), nullable=False),
        sa.Column('query_text', sa.Text(), nullable=True),
        sa.Column('response_data', sa.JSON(), nullable=False),
        sa.Column('fields_extracted', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.func.now(), nullable=False),
        sa.Column('expires_at', sa.TIMESTAMP(), nullable=False),
        sa.Column('hit_count', sa.Integer(), nullable=False, server_default='1'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('exa_cache_key_idx', 'exa_cache', ['cache_key'], unique=True)
    op.create_index('exa_cache_expires_idx', 'exa_cache', ['expires_at'])


def downgrade() -> None:
    op.drop_index('exa_cache_expires_idx', table_name='exa_cache')
    op.drop_index('exa_cache_key_idx', table_name='exa_cache')
    op.drop_table('exa_cache')
