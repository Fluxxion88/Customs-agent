"""add denormalized fields to corrections for RAG

Revision ID: c3e9fcb8cd1e
Revises: 917f3849e635
Create Date: 2026-05-13 12:46:05.041508

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3e9fcb8cd1e'
down_revision: Union[str, Sequence[str], None] = '917f3849e635'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Добавляем колонки
    op.add_column('corrections', sa.Column('code_agent', sa.String(20), nullable=True))
    op.add_column('corrections', sa.Column('item_name', sa.String(1000), nullable=True))
    op.add_column('corrections', sa.Column('item_url', sa.String(2000), nullable=True))
    op.add_column('corrections', sa.Column('cls_code', sa.String(20), nullable=True))
    op.add_column('corrections', sa.Column('ver_code', sa.String(20), nullable=True))
    op.add_column('corrections', sa.Column('dec_code', sa.String(20), nullable=True))
    op.add_column('corrections', sa.Column('agent_color', sa.String(20), nullable=True))
    op.add_column('corrections', sa.Column(
        'embedding_status',
        sa.String(20),
        nullable=False,
        server_default='pending',
    ))

    # 2. Backfill для существующих записей через JOIN с items
    op.execute("""
        UPDATE corrections c
        SET
            code_agent  = i.agent_code,
            item_name   = i.product_name,
            item_url    = i.site_url,
            agent_color = i.agent_color,
            cls_code    = (i.phase3_data ->> 'code'),
            ver_code    = (i.phase4_data ->> 'verify_code'),
            dec_code    = CASE
                WHEN i.phase45_used = true THEN (i.phase45_data ->> 'code')
                ELSE NULL
            END
        FROM items i
        WHERE c.item_id = i.id
    """)


def downgrade() -> None:
    op.drop_column('corrections', 'embedding_status')
    op.drop_column('corrections', 'agent_color')
    op.drop_column('corrections', 'dec_code')
    op.drop_column('corrections', 'ver_code')
    op.drop_column('corrections', 'cls_code')
    op.drop_column('corrections', 'item_url')
    op.drop_column('corrections', 'item_name')
    op.drop_column('corrections', 'code_agent')
