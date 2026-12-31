"""Add classroom update timestamp.

Revision ID: c91b2b6b3d20
Revises: 8a0a3799e19e
"""
from alembic import op
import sqlalchemy as sa

revision = "c91b2b6b3d20"
down_revision = "8a0a3799e19e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "classrooms",
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("classrooms", "updated_at")
