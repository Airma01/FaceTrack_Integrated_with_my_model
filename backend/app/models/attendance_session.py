from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.models.base import Base, utc_now


class AttendanceSession(Base):
    __tablename__ = "attendance_sessions"
    __table_args__ = (
        CheckConstraint("end_time > start_time", name="ck_attendance_sessions_time_order"),
        CheckConstraint("status IN ('scheduled', 'active', 'completed', 'cancelled')", name="ck_attendance_sessions_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    classroom_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_name: Mapped[str] = mapped_column(String(100), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="scheduled", server_default="scheduled")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now())
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalized_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    recognized_face_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    unknown_face_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    low_confidence_face_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    invalid_face_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")

    classroom: Mapped["Classroom"] = relationship(back_populates="attendance_sessions")
    creator: Mapped["User | None"] = relationship(back_populates="created_sessions", foreign_keys=[created_by])
    attendance_records: Mapped[list["Attendance"]] = relationship(back_populates="session", passive_deletes=True)

    @validates("start_time", "end_time")
    def validate_time_order(self, key: str, value: datetime) -> datetime:
        other = self.end_time if key == "start_time" else self.start_time
        if other is not None and ((key == "start_time" and value >= other) or (key == "end_time" and value <= other)):
            raise ValueError("end_time must be later than start_time")
        return value

    @validates("status")
    def validate_status(self, _key: str, value: str) -> str:
        if value not in {"scheduled", "active", "completed", "cancelled"}:
            raise ValueError("unsupported attendance session status")
        return value
