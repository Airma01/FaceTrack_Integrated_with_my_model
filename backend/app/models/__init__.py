"""Application database models. Importing this module registers all tables."""
from app.models.base import Base
from app.models.student import Student
from app.models.face_embedding import FaceEmbedding
from app.models.user import User
from app.models.classroom import Classroom
from app.models.attendance_session import AttendanceSession
from app.models.attendance import Attendance
from app.models.attendance_audit import AttendanceAuditLog

__all__ = ["Base", "Student", "FaceEmbedding", "User", "Classroom", "AttendanceSession", "Attendance", "AttendanceAuditLog"]
