"""Add recognition counters, explicit session finalization, and attendance audit.

Revision ID: b7a3d8c41f02
Revises: ff5ad9e93021
"""
from alembic import op
import sqlalchemy as sa

revision = "b7a3d8c41f02"
down_revision = "ff5ad9e93021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attendance_sessions", sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("attendance_sessions", sa.Column("finalized_by", sa.Integer(), nullable=True))
    op.create_index("ix_attendance_sessions_finalized_by", "attendance_sessions", ["finalized_by"])
    op.create_foreign_key("fk_attendance_sessions_finalized_by_users", "attendance_sessions", "users", ["finalized_by"], ["id"], ondelete="SET NULL")
    for name in ("recognized_face_count", "unknown_face_count", "low_confidence_face_count", "invalid_face_count"):
        op.add_column("attendance_sessions", sa.Column(name, sa.BigInteger(), server_default="0", nullable=False))

    op.create_table(
        "attendance_audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("attendance_id", sa.Integer(), nullable=False),
        sa.Column("changed_by", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("old_status", sa.String(length=30), nullable=True),
        sa.Column("new_status", sa.String(length=30), nullable=False),
        sa.Column("old_recognition_method", sa.String(length=30), nullable=True),
        sa.Column("new_recognition_method", sa.String(length=30), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["attendance_id"], ["attendance.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_attendance_audit_logs_attendance_id", "attendance_audit_logs", ["attendance_id"])
    op.create_index("ix_attendance_audit_logs_changed_by", "attendance_audit_logs", ["changed_by"])


def downgrade() -> None:
    op.drop_index("ix_attendance_audit_logs_changed_by", table_name="attendance_audit_logs")
    op.drop_index("ix_attendance_audit_logs_attendance_id", table_name="attendance_audit_logs")
    op.drop_table("attendance_audit_logs")
    for name in ("invalid_face_count", "low_confidence_face_count", "unknown_face_count", "recognized_face_count"):
        op.drop_column("attendance_sessions", name)
    op.drop_constraint("fk_attendance_sessions_finalized_by_users", "attendance_sessions", type_="foreignkey")
    op.drop_index("ix_attendance_sessions_finalized_by", table_name="attendance_sessions")
    op.drop_column("attendance_sessions", "finalized_by")
    op.drop_column("attendance_sessions", "finalized_at")
