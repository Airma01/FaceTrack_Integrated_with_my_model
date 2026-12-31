from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy import event
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship, validates

from app.models.base import Base, utc_now


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint("student_id", "session_id", name="uq_attendance_student_session"),
        CheckConstraint("status IN ('present', 'late', 'absent', 'excused')", name="ck_attendance_status"),
        CheckConstraint("recognition_method IS NULL OR recognition_method IN ('face_recognition', 'manual')", name="ck_attendance_recognition_method"),
        CheckConstraint("confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)", name="ck_attendance_confidence_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("attendance_sessions.id", ondelete="RESTRICT"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="present", server_default="present")
    check_in_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recognition_method: Mapped[str | None] = mapped_column(String(30))
    confidence_score: Mapped[float | None] = mapped_column(Float)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now())

    student: Mapped["Student"] = relationship(back_populates="attendance_records")
    session: Mapped["AttendanceSession"] = relationship(back_populates="attendance_records")
    recorder: Mapped["User | None"] = relationship(back_populates="attendance_records", foreign_keys=[recorded_by])

    @validates("status")
    def validate_status(self, _key: str, value: str) -> str:
        if value not in {"present", "late", "absent", "excused"}:
            raise ValueError("unsupported attendance status")
        return value

    @validates("recognition_method")
    def validate_recognition_method(self, _key: str, value: str | None) -> str | None:
        if value is not None and value not in {"face_recognition", "manual"}:
            raise ValueError("recognition_method must be face_recognition or manual")
        return value

    @validates("confidence_score")
    def validate_confidence_score(self, _key: str, value: float | None) -> float | None:
        if value is not None and not 0 <= value <= 1:
            raise ValueError("confidence_score must be between 0 and 1")
        return value


@event.listens_for(Session, "before_flush")
def validate_attendance_classroom(session: Session, _flush_context, _instances) -> None:
    """Reject attendance unless its student is assigned to the session's classroom."""
    for attendance in (obj for obj in session.new.union(session.dirty) if isinstance(obj, Attendance)):
        student = attendance.student
        attendance_session = attendance.session
        if student is None and attendance.student_id is not None:
            student = session.get(Student, attendance.student_id)
        if attendance_session is None and attendance.session_id is not None:
            attendance_session = session.get(AttendanceSession, attendance.session_id)
        if student is None or attendance_session is None:
            # Foreign key errors provide the appropriate failure if either row does not exist.
            continue
        student_classroom_id = student.classroom_id or (student.classroom.id if student.classroom is not None else None)
        session_classroom_id = attendance_session.classroom_id or (
            attendance_session.classroom.id if attendance_session.classroom is not None else None
        )
        if student_classroom_id != session_classroom_id:
            raise ValueError("student must belong to the classroom associated with the attendance session")


# Resolved at runtime after all model modules are imported.
from app.models.student import Student  # noqa: E402
from app.models.attendance_session import AttendanceSession  # noqa: E402
