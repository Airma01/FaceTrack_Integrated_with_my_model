"""Track the start of inactive embedding retention.

Revision ID: ff5ad9e93021
Revises: eb9363ad8151
"""
from alembic import op
import sqlalchemy as sa

revision = "ff5ad9e93021"
down_revision = "eb9363ad8151"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("face_embeddings", sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("face_embeddings", "deactivated_at")
