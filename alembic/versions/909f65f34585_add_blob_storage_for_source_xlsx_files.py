"""add blob storage for source xlsx files

Revision ID: 909f65f34585
Revises: e36cb077ebb6
Create Date: 2026-05-05 18:29:12.394593

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '909f65f34585'
down_revision: Union[str, Sequence[str], None] = 'e36cb077ebb6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('runs', sa.Column('original_xlsx_data', sa.LargeBinary(), nullable=True))
    op.add_column('runs', sa.Column('original_xlsx_size', sa.Integer(), nullable=True))
    op.add_column('correction_uploads', sa.Column('xlsx_data', sa.LargeBinary(), nullable=True))
    op.add_column('correction_uploads', sa.Column('xlsx_size', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('correction_uploads', 'xlsx_size')
    op.drop_column('correction_uploads', 'xlsx_data')
    op.drop_column('runs', 'original_xlsx_size')
    op.drop_column('runs', 'original_xlsx_data')
