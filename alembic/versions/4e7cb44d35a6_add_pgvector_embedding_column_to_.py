"""add pgvector embedding column to corrections

Revision ID: 4e7cb44d35a6
Revises: c3e9fcb8cd1e
Create Date: 2026-05-13 16:17:21.063304

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


# revision identifiers, used by Alembic.
revision: str = '4e7cb44d35a6'
down_revision: Union[str, Sequence[str], None] = 'c3e9fcb8cd1e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Включить расширение pgvector (no-op если уже включено)
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # 2. Добавить колонку embedding
    op.add_column(
        'corrections',
        sa.Column('embedding', Vector(1536), nullable=True),
    )

    # 3. HNSW индекс для быстрого поиска cosine-distance
    # Имя индекса короткое, чтобы не упереться в PG limit 63 символов
    op.execute(
        "CREATE INDEX IF NOT EXISTS corrections_embedding_hnsw_idx "
        "ON corrections USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS corrections_embedding_hnsw_idx")
    op.drop_column('corrections', 'embedding')
    # CREATE EXTENSION НЕ откатываем — может использоваться другими таблицами в будущем
