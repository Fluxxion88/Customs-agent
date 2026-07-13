"""add expert_feedback and expert_feedback_files tables

Revision ID: 22c284563ffa
Revises: 909f65f34585
Create Date: 2026-05-05 18:54:13.520589

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '22c284563ffa'
down_revision: Union[str, Sequence[str], None] = '909f65f34585'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "expert_feedback",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.func.now()),
        sa.Column("note", sa.Text(), nullable=False),
    )
    op.create_table(
        "expert_feedback_files",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("feedback_id", sa.Integer(), sa.ForeignKey("expert_feedback.id"), index=True),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("file_data", sa.LargeBinary(), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("uploaded_at", sa.TIMESTAMP(), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("expert_feedback_files")
    op.drop_table("expert_feedback")
