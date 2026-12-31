from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.models.base import Base, utc_now


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('admin', 'teacher', 'operator')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="teacher", server_default="teacher")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now())

    classrooms: Mapped[list["Classroom"]] = relationship(back_populates="teacher", foreign_keys="Classroom.teacher_id")
    created_sessions: Mapped[list["AttendanceSession"]] = relationship(back_populates="creator", foreign_keys="AttendanceSession.created_by")
    attendance_records: Mapped[list["Attendance"]] = relationship(back_populates="recorder", foreign_keys="Attendance.recorded_by")

    @validates("role")
    def validate_role(self, _key: str, value: str) -> str:
        if value not in {"admin", "teacher", "operator"}:
            raise ValueError("role must be admin, teacher, or operator")
        return value
