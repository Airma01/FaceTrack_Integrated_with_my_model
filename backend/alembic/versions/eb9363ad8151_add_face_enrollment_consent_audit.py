"""Add consent provenance to face enrollments.

Revision ID: eb9363ad8151
Revises: c91b2b6b3d20
"""
from alembic import op
import sqlalchemy as sa

revision = "eb9363ad8151"
down_revision = "c91b2b6b3d20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing rows have no consent provenance; keep them explicitly unknown.
    op.add_column("face_embeddings", sa.Column("consented_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("face_embeddings", sa.Column("consented_by", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_face_embeddings_consented_by_users", "face_embeddings", "users", ["consented_by"], ["id"], ondelete="SET NULL")
    op.create_index("ix_face_embeddings_consented_by", "face_embeddings", ["consented_by"])


def downgrade() -> None:
    op.drop_index("ix_face_embeddings_consented_by", table_name="face_embeddings")
    op.drop_constraint("fk_face_embeddings_consented_by_users", "face_embeddings", type_="foreignkey")
    op.drop_column("face_embeddings", "consented_by")
    op.drop_column("face_embeddings", "consented_at")
