from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utc_now


class Classroom(Base):
    __tablename__ = "classrooms"
    __table_args__ = (UniqueConstraint("class_name", "section", "academic_year", name="uq_classroom_name_section_year"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_name: Mapped[str] = mapped_column(String(100), nullable=False)
    section: Mapped[str] = mapped_column(String(30), nullable=False)
    academic_year: Mapped[str] = mapped_column(String(30), nullable=False)
    room_number: Mapped[str | None] = mapped_column(String(50))
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now())

    teacher: Mapped["User | None"] = relationship(back_populates="classrooms", foreign_keys=[teacher_id])
    students: Mapped[list["Student"]] = relationship(back_populates="classroom", passive_deletes=True)
    attendance_sessions: Mapped[list["AttendanceSession"]] = relationship(back_populates="classroom", passive_deletes=True)
