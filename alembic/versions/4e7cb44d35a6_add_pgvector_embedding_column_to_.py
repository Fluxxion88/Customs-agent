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
    # 1. Enable the pgvector extension (no-op if already enabled)
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # 2. Add the embedding column
    op.add_column(
        'corrections',
        sa.Column('embedding', Vector(1536), nullable=True),
    )

    # 3. HNSW index for fast cosine-distance search
    # Keep the index name short so it stays within PG's 63-character limit
    op.execute(
        "CREATE INDEX IF NOT EXISTS corrections_embedding_hnsw_idx "
        "ON corrections USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS corrections_embedding_hnsw_idx")
    op.drop_column('corrections', 'embedding')
    # We do NOT roll back CREATE EXTENSION — it may be used by other tables in the future
