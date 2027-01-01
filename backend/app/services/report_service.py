"""Database-backed attendance reporting. Only finalized sessions affect reports."""
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models import Attendance, AttendanceSession, Classroom, Student, User

STATUSES = ("present", "late", "absent", "excused")


def _assert_classroom_access(db: Session, classroom_id: int, user: User):
    if user.role == "teacher":
        room = db.get(Classroom, classroom_id)
        if room is None or room.teacher_id != user.id:
            raise HTTPException(status_code=403, detail="Teachers can view reports only for assigned classrooms")


def _attendance_query(user: User):
    query = select(Attendance).join(AttendanceSession, Attendance.session_id == AttendanceSession.id).where(
        AttendanceSession.finalized_at.is_not(None))
    if user.role == "teacher":
        query = query.join(Classroom, AttendanceSession.classroom_id == Classroom.id).where(Classroom.teacher_id == user.id)
    return query


def _session_query(user: User):
    query = select(AttendanceSession).where(AttendanceSession.finalized_at.is_not(None))
    if user.role == "teacher":
        query = query.select_from(AttendanceSession).join(
            Classroom, AttendanceSession.classroom_id == Classroom.id
        ).where(Classroom.teacher_id == user.id)
    return query


def _status_counts(db: Session, user: User, classroom_id: int | None = None,
                   session_date: date | None = None, student_id: int | None = None,
                   academic_year: str | None = None):
    query = select(Attendance.status, func.count(Attendance.id)).join(
        AttendanceSession, Attendance.session_id == AttendanceSession.id).where(AttendanceSession.finalized_at.is_not(None))
    if user.role == "teacher":
        query = query.join(Classroom, AttendanceSession.classroom_id == Classroom.id).where(Classroom.teacher_id == user.id)
    if classroom_id is not None:
        query = query.where(AttendanceSession.classroom_id == classroom_id)
    if session_date is not None:
        query = query.where(AttendanceSession.session_date == session_date)
    if student_id is not None:
        query = query.where(Attendance.student_id == student_id)
    if academic_year is not None:
        if user.role != "teacher":
            query = query.join(Classroom, AttendanceSession.classroom_id == Classroom.id)
        query = query.where(Classroom.academic_year == academic_year)
    return {status: count for status, count in db.execute(query.group_by(Attendance.status)).all()}


def _expected_slots(db: Session, user: User, classroom_id: int | None = None) -> int:
    sessions_query = select(AttendanceSession.classroom_id, func.count(AttendanceSession.id)).where(
        AttendanceSession.finalized_at.is_not(None))
    if user.role == "teacher":
        sessions_query = sessions_query.select_from(AttendanceSession).join(
            Classroom, AttendanceSession.classroom_id == Classroom.id
        ).where(Classroom.teacher_id == user.id)
    if classroom_id is not None:
        sessions_query = sessions_query.where(AttendanceSession.classroom_id == classroom_id)
    sessions_query = sessions_query.group_by(AttendanceSession.classroom_id)
    session_counts = dict(db.execute(sessions_query).all())
    if not session_counts:
        return 0
    return sum(sessions * (db.scalar(select(func.count(Student.id)).where(
        Student.status == "active", Student.classroom_id == room_id)) or 0)
        for room_id, sessions in session_counts.items())


def _percentage(counts: dict[str, int], expected: int) -> tuple[float, int]:
    denominator = max(0, expected - counts.get("excused", 0))
    numerator = counts.get("present", 0) + counts.get("late", 0)
    return (round((numerator / denominator) * 100, 2) if denominator else 0.0, denominator)


def overview(db: Session, user: User) -> dict:
    classroom_conditions = [Classroom.is_active.is_(True)]
    if user.role == "teacher":
        classroom_conditions.append(Classroom.teacher_id == user.id)

    total_classrooms = db.scalar(
        select(func.count(Classroom.id)).select_from(Classroom).where(*classroom_conditions)
    ) or 0
    total_students = db.scalar(
        select(func.count(Student.id))
        .select_from(Student)
        .join(Classroom, Student.classroom_id == Classroom.id)
        .where(Student.status == "active", *classroom_conditions)
    ) or 0
    counts = _status_counts(db, user)
    percent, denominator = _percentage(counts, _expected_slots(db, user))

    pending_query = (select(AttendanceSession.id, AttendanceSession.session_name,
                            AttendanceSession.session_date, Classroom.id,
                            Classroom.class_name, Classroom.section)
                     .select_from(AttendanceSession)
                     .join(Classroom, AttendanceSession.classroom_id == Classroom.id)
                     .where(AttendanceSession.status == "completed",
                            AttendanceSession.finalized_at.is_(None), *classroom_conditions)
                     .order_by(AttendanceSession.session_date.desc(), AttendanceSession.id.desc()))
    pending_finalization = [
        {"session_id": session_id, "session_name": session_name, "session_date": session_date,
         "classroom_id": room_id, "classroom_name": f"{class_name} · {section}"}
        for session_id, session_name, session_date, room_id, class_name, section
        in db.execute(pending_query).all()
    ]

    session_counts = dict(db.execute(
        select(AttendanceSession.classroom_id, func.count(AttendanceSession.id))
        .select_from(AttendanceSession)
        .join(Classroom, AttendanceSession.classroom_id == Classroom.id)
        .where(AttendanceSession.finalized_at.is_not(None), *classroom_conditions)
        .group_by(AttendanceSession.classroom_id)
    ).all())
    class_rows = db.execute(
        select(Classroom.id, Classroom.class_name, Classroom.section, func.count(Student.id))
        .select_from(Classroom)
        .outerjoin(Student, (Student.classroom_id == Classroom.id) & (Student.status == "active"))
        .where(*classroom_conditions, Classroom.id.in_(session_counts or {-1}))
        .group_by(Classroom.id, Classroom.class_name, Classroom.section)
    ).all()
    by_classroom = []
    for room_id, class_name, section, student_count in class_rows:
        class_counts = _status_counts(db, user, classroom_id=room_id)
        class_pct, _ = _percentage(class_counts, session_counts.get(room_id, 0) * student_count)
        by_classroom.append({"classroom_id": room_id, "classroom_name": f"{class_name} · {section}",
                             "students": student_count, "attendance_percentage": class_pct,
                             **{key: class_counts.get(key, 0) for key in STATUSES}})
    return {"total_students": total_students, "total_classrooms": total_classrooms,
            "attendance_records": sum(counts.values()), **{key: counts.get(key, 0) for key in STATUSES},
            "attendance_percentage": percent, "attendance_denominator": denominator,
            "by_classroom": by_classroom, "pending_finalization": pending_finalization}


def attendance_rows(db: Session, user: User, *, session_date: date | None = None,
                    classroom_id: int | None = None, student_id: int | None = None,
                    status: str | None = None, year: int | None = None, month: int | None = None,
                    academic_year: str | None = None,
                    limit: int = 50, offset: int = 0) -> dict:
    query = _attendance_query(user).options(joinedload(Attendance.student),
        joinedload(Attendance.session).joinedload(AttendanceSession.classroom))
    if session_date is not None:
        query = query.where(AttendanceSession.session_date == session_date)
    if classroom_id is not None:
        query = query.where(AttendanceSession.classroom_id == classroom_id)
    if student_id is not None:
        query = query.where(Attendance.student_id == student_id)
    if status is not None:
        query = query.where(Attendance.status == status)
    if year is not None:
        query = query.where(func.extract("year", AttendanceSession.session_date) == year)
    if month is not None:
        query = query.where(func.extract("month", AttendanceSession.session_date) == month)
    if academic_year is not None:
        if user.role != "teacher":
            query = query.join(Classroom, AttendanceSession.classroom_id == Classroom.id)
        query = query.where(Classroom.academic_year == academic_year)
    count = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    records = db.scalars(query.order_by(AttendanceSession.session_date.desc(), Attendance.id.desc()).limit(limit).offset(offset)).unique().all()
    items = []
    for row in records:
        room = row.session.classroom
        student = row.student
        items.append({"id": row.id, "student_id": row.student_id, "student_code": student.student_code,
            "student_name": " ".join(x for x in (student.first_name, student.middle_name, student.last_name) if x),
            "classroom_id": room.id, "classroom_name": f"{room.class_name} · {room.section}",
            "session_id": row.session_id, "session_name": row.session.session_name,
            "session_date": row.session.session_date, "check_in_time": row.check_in_time,
            "status": row.status, "recognition_method": row.recognition_method})
    return {"items": items, "total": count, "limit": limit, "offset": offset}


def daily_report(db: Session, user: User, session_date: date, classroom_id: int | None = None,
                 academic_year: str | None = None, limit: int = 100, offset: int = 0,
                 status: str | None = None) -> dict:
    result = attendance_rows(db, user, session_date=session_date, classroom_id=classroom_id,
                             academic_year=academic_year, status=status, limit=limit, offset=offset)
    counts = _status_counts(db, user, classroom_id=classroom_id, session_date=session_date,
                            academic_year=academic_year)
    result["summary"] = {key: counts.get(key, 0) for key in STATUSES}
    result["summary"]["total"] = sum(counts.values())
    return result


def monthly_report(db: Session, user: User, year: int, month: int,
                   classroom_id: int | None = None, limit: int = 100, offset: int = 0) -> dict:
    result = attendance_rows(db, user, year=year, month=month, classroom_id=classroom_id, limit=limit, offset=offset)
    grouped_query = select(AttendanceSession.session_date, Attendance.status, func.count(Attendance.id)).join(
        Attendance, Attendance.session_id == AttendanceSession.id).where(
        AttendanceSession.finalized_at.is_not(None), func.extract("year", AttendanceSession.session_date) == year,
        func.extract("month", AttendanceSession.session_date) == month)
    if user.role == "teacher":
        grouped_query = grouped_query.join(Classroom, AttendanceSession.classroom_id == Classroom.id).where(Classroom.teacher_id == user.id)
    if classroom_id is not None:
        grouped_query = grouped_query.where(AttendanceSession.classroom_id == classroom_id)
    grouped = {}
    for day, status_value, count in db.execute(grouped_query.group_by(AttendanceSession.session_date, Attendance.status)).all():
        grouped.setdefault(day.isoformat(), {key: 0 for key in STATUSES})[status_value] = count
    result["daily_totals"] = [{"date": day, **counts, "total": sum(counts.values())} for day, counts in sorted(grouped.items())]
    return result


def classroom_report(db: Session, user: User, classroom_id: int) -> dict:
    _assert_classroom_access(db, classroom_id, user)
    room = db.get(Classroom, classroom_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Classroom not found")
    counts = _status_counts(db, user, classroom_id=classroom_id)
    expected = _expected_slots(db, user, classroom_id)
    percent, denominator = _percentage(counts, expected)
    total_students = db.scalar(select(func.count(Student.id)).where(
        Student.classroom_id == classroom_id, Student.status == "active")) or 0
    finalized_sessions = db.scalar(select(func.count(AttendanceSession.id)).where(
        AttendanceSession.classroom_id == classroom_id, AttendanceSession.finalized_at.is_not(None))) or 0
    return {"classroom_id": room.id, "classroom_name": f"{room.class_name} · {room.section}",
            "total_students": total_students, "finalized_sessions": finalized_sessions,
            **{key: counts.get(key, 0) for key in STATUSES}, "attendance_percentage": percent,
            "attendance_denominator": denominator}


def student_report(db: Session, user: User, student_id: int) -> dict:
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    if user.role == "teacher":
        if student.classroom_id is None:
            raise HTTPException(status_code=403, detail="Teachers cannot view reports for unassigned students")
        _assert_classroom_access(db, student.classroom_id, user)
    counts = _status_counts(db, user, student_id=student_id)
    sessions_query = select(func.count(AttendanceSession.id)).where(
        AttendanceSession.classroom_id == student.classroom_id, AttendanceSession.finalized_at.is_not(None))
    if user.role == "teacher":
        sessions_query = sessions_query.join(Classroom).where(Classroom.teacher_id == user.id)
    total_sessions = db.scalar(sessions_query) or 0
    percent, denominator = _percentage(counts, total_sessions)
    history = attendance_rows(db, user, student_id=student_id, limit=100, offset=0)
    return {"student_id": student.id, "student_code": student.student_code,
            "student_name": " ".join(x for x in (student.first_name, student.middle_name, student.last_name) if x),
            "classroom_id": student.classroom_id, "total_sessions": total_sessions,
            **{key: counts.get(key, 0) for key in STATUSES}, "attendance_percentage": percent,
            "attendance_denominator": denominator, "history": history["items"]}


def trends(db: Session, user: User, start_date: date | None, end_date: date | None,
           classroom_id: int | None = None) -> list[dict]:
    query = select(AttendanceSession.session_date, AttendanceSession.classroom_id, Attendance.status,
                   func.count(Attendance.id)).join(Attendance, Attendance.session_id == AttendanceSession.id).where(
        AttendanceSession.finalized_at.is_not(None))
    if user.role == "teacher":
        query = query.join(Classroom, AttendanceSession.classroom_id == Classroom.id).where(Classroom.teacher_id == user.id)
    if start_date is not None:
        query = query.where(AttendanceSession.session_date >= start_date)
    if end_date is not None:
        query = query.where(AttendanceSession.session_date <= end_date)
    if classroom_id is not None:
        query = query.where(AttendanceSession.classroom_id == classroom_id)
    grouped = {}
    for day, room_id, status_value, count in db.execute(query.group_by(
        AttendanceSession.session_date, AttendanceSession.classroom_id, Attendance.status)).all():
        entry = grouped.setdefault(day, {"date": day, "counts": {key: 0 for key in STATUSES}})
        entry["counts"][status_value] += count
    return [{"date": day, **entry["counts"]} for day, entry in sorted(grouped.items())]


def low_attendance(db: Session, user: User, threshold: float, limit: int, offset: int) -> dict:
    final_sessions = select(AttendanceSession.classroom_id, func.count(AttendanceSession.id).label("sessions")).where(
        AttendanceSession.finalized_at.is_not(None)).group_by(AttendanceSession.classroom_id).subquery()
    attendance_count = select(Attendance.student_id.label("student_id"),
        func.count(Attendance.id).filter(Attendance.status == "present").label("present"),
        func.count(Attendance.id).filter(Attendance.status == "late").label("late"),
        func.count(Attendance.id).filter(Attendance.status == "excused").label("excused")).join(
        AttendanceSession, Attendance.session_id == AttendanceSession.id).where(
        AttendanceSession.finalized_at.is_not(None)).group_by(Attendance.student_id).subquery()
    query = select(Student, Classroom, final_sessions.c.sessions,
        func.coalesce(attendance_count.c.present, 0), func.coalesce(attendance_count.c.late, 0),
        func.coalesce(attendance_count.c.excused, 0)).join(Classroom, Student.classroom_id == Classroom.id).join(
        final_sessions, final_sessions.c.classroom_id == Classroom.id).outerjoin(
        attendance_count, attendance_count.c.student_id == Student.id).where(Student.status == "active")
    if user.role == "teacher":
        query = query.where(Classroom.teacher_id == user.id)
    expected_denominator = final_sessions.c.sessions - func.coalesce(attendance_count.c.excused, 0)
    pct = (func.coalesce(attendance_count.c.present, 0) + func.coalesce(attendance_count.c.late, 0)) * 100.0 / func.nullif(expected_denominator, 0)
    query = query.where(pct < threshold)
    count = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = db.execute(query.order_by(pct, Student.last_name, Student.first_name).limit(limit).offset(offset)).all()
    items = []
    for student, room, sessions, present, late, excused in rows:
        denominator = max(0, sessions - excused)
        items.append({"student_id": student.id, "student_code": student.student_code,
            "student_name": " ".join(x for x in (student.first_name, student.middle_name, student.last_name) if x),
            "classroom_id": room.id, "classroom_name": f"{room.class_name} · {room.section}",
            "attendance_percentage": round((present + late) * 100 / denominator, 2) if denominator else 0.0,
            "present": present, "late": late, "excused": excused, "finalized_sessions": sessions})
    return {"threshold": threshold, "items": items, "total": count, "limit": limit, "offset": offset}
