from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models import Attendance, AttendanceSession, Classroom, Student, User
from app.schemas.dashboard import DashboardSummary

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    classroom_scope = select(Classroom.id)
    if user.role == "teacher":
        classroom_scope = classroom_scope.where(Classroom.teacher_id == user.id)

    student_query = select(func.count(Student.id)).where(Student.status == "active")
    classroom_query = select(func.count(Classroom.id)).where(Classroom.is_active.is_(True))
    if user.role == "teacher":
        student_query = student_query.where(Student.classroom_id.in_(classroom_scope))
        classroom_query = classroom_query.where(Classroom.teacher_id == user.id)

    total_students = db.scalar(student_query) or 0
    total_classrooms = db.scalar(classroom_query) or 0
    total_users = db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0

    attendance_query = select(Attendance.status, func.count(Attendance.id)).join(
        AttendanceSession, Attendance.session_id == AttendanceSession.id
    ).where(AttendanceSession.session_date == date.today()).group_by(Attendance.status)
    if user.role == "teacher":
        attendance_query = attendance_query.where(AttendanceSession.classroom_id.in_(classroom_scope))
    counts = {status: count for status, count in db.execute(attendance_query).all()}
    return DashboardSummary(
        total_active_students=total_students,
        total_classrooms=total_classrooms,
        total_active_users=total_users,
        today_attendance_count=sum(counts.values()),
        today_present_count=counts.get("present", 0),
        today_late_count=counts.get("late", 0),
        today_absent_count=counts.get("absent", 0),
    )
