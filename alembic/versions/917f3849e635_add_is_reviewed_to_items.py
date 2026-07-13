"""add is_reviewed to items

Revision ID: 917f3849e635
Revises: 22c284563ffa
Create Date: 2026-05-12 15:31:14.967956

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '917f3849e635'
down_revision: Union[str, Sequence[str], None] = '22c284563ffa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'items',
        sa.Column('is_reviewed', sa.Boolean(), nullable=False, server_default=sa.text('false'))
    )


def downgrade() -> None:
    op.drop_column('items', 'is_reviewed')
