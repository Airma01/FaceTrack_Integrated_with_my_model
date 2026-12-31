from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.dependencies import get_current_user, require_roles
from app.database import get_db
from app.models import Attendance, AttendanceAuditLog, AttendanceSession, Classroom, Student, User
from app.schemas.attendance import (AttendanceManualCreate, AttendancePage, AttendanceRead, AttendanceStatusUpdate,
                                    AttendanceUpdate, FinalizeAttendanceRequest, FinalizeAttendanceResponse,
                                    AttendanceAuditRead, UnmarkedStudent, UnmarkedStudents)

router = APIRouter(prefix="/attendance", tags=["attendance"])
student_router = APIRouter(prefix="/students", tags=["attendance"])
session_tools_router = APIRouter(prefix="/attendance-sessions", tags=["attendance"])
MANAGERS = Depends(require_roles("admin", "teacher", "operator"))
VIEWERS = Depends(require_roles("admin", "teacher", "operator"))
SESSION_MANAGERS = Depends(require_roles("admin", "teacher"))


def _assert_classroom_access(db: Session, classroom_id: int, user: User, *, write: bool = False):
    if user.role == "teacher":
        room = db.get(Classroom, classroom_id)
        if room is None or room.teacher_id != user.id:
            raise HTTPException(status_code=403, detail="Teachers can manage attendance only in assigned classrooms")


def _session(db: Session, session_id: int, user: User) -> AttendanceSession:
    item = db.scalar(select(AttendanceSession).options(joinedload(AttendanceSession.classroom))
                     .where(AttendanceSession.id == session_id))
    if item is None:
        raise HTTPException(status_code=404, detail="Attendance session not found")
    _assert_classroom_access(db, item.classroom_id, user)
    return item


def _row_read(row: Attendance) -> AttendanceRead:
    session = row.session
    student = row.student
    classroom = session.classroom if session else None
    return AttendanceRead(
        id=row.id, student_id=row.student_id, session_id=row.session_id, status=row.status,
        check_in_time=row.check_in_time, recognition_method=row.recognition_method,
        confidence_score=row.confidence_score, recorded_by=row.recorded_by, notes=row.notes,
        created_at=row.created_at, updated_at=row.updated_at,
        student_code=student.student_code if student else None,
        student_name=" ".join(x for x in (student.first_name, student.middle_name, student.last_name) if x) if student else None,
        classroom_id=classroom.id if classroom else None,
        classroom_name=f"{classroom.class_name} · {classroom.section}" if classroom else None,
        session_name=session.session_name if session else None, session_date=session.session_date if session else None,
        recorder_name=row.recorder.full_name if row.recorder else None,
    )


def _get_attendance(db: Session, attendance_id: int, user: User) -> Attendance:
    row = db.scalar(select(Attendance).options(joinedload(Attendance.student), joinedload(Attendance.recorder),
        joinedload(Attendance.session).joinedload(AttendanceSession.classroom)).where(Attendance.id == attendance_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Attendance record not found")
    _assert_classroom_access(db, row.session.classroom_id, user)
    return row


def _audit(db: Session, row: Attendance, user: User, action: str, old_status: str | None,
           old_method: str | None, reason: str | None):
    db.add(AttendanceAuditLog(attendance_id=row.id, changed_by=user.id, action=action,
                              old_status=old_status, new_status=row.status,
                              old_recognition_method=old_method, new_recognition_method=row.recognition_method,
                              reason=reason))


@router.post("/manual", response_model=AttendanceRead, status_code=201, dependencies=[MANAGERS])
def create_manual_attendance(payload: AttendanceManualCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = _session(db, payload.session_id, user)
    if item.status not in {"active", "completed"}:
        raise HTTPException(status_code=409, detail="Manual attendance can be recorded only for active or completed sessions")
    student = db.get(Student, payload.student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    if student.classroom_id != item.classroom_id:
        raise HTTPException(status_code=409, detail="Student does not belong to this session's classroom")
    if student.status != "active":
        raise HTTPException(status_code=409, detail="Archived students cannot receive attendance records")
    if db.scalar(select(Attendance.id).where(Attendance.student_id == student.id, Attendance.session_id == item.id)):
        raise HTTPException(status_code=409, detail="Attendance is already recorded for this student and session")
    row = Attendance(student_id=student.id, session_id=item.id, status=payload.status,
                     check_in_time=payload.check_in_time, recognition_method="manual",
                     confidence_score=None, recorded_by=user.id, notes=payload.reason)
    db.add(row)
    try:
        db.flush()
        _audit(db, row, user, "created", None, None, payload.reason)
        db.commit()
        row = _get_attendance(db, row.id, user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Attendance already exists for this student and session") from exc
    return _row_read(row)


def _attendance_query(user: User):
    query = select(Attendance).join(Attendance.session).join(Attendance.student).options(
        joinedload(Attendance.student), joinedload(Attendance.recorder),
        joinedload(Attendance.session).joinedload(AttendanceSession.classroom))
    if user.role == "teacher":
        query = query.join(Classroom, AttendanceSession.classroom_id == Classroom.id).where(Classroom.teacher_id == user.id)
    return query


@router.get("", response_model=AttendancePage, dependencies=[VIEWERS])
def list_attendance(session_id: int | None = None, student_id: int | None = None, classroom_id: int | None = None,
                    session_date: date | None = None, status_filter: str | None = Query(default=None, alias="status"),
                    limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if status_filter and status_filter not in {"present", "late", "absent", "excused"}:
        raise HTTPException(status_code=422, detail="status must be present, late, absent or excused")
    query = _attendance_query(user)
    if session_id is not None:
        query = query.where(Attendance.session_id == session_id)
    if student_id is not None:
        query = query.where(Attendance.student_id == student_id)
    if classroom_id is not None:
        query = query.where(AttendanceSession.classroom_id == classroom_id)
    if session_date is not None:
        query = query.where(AttendanceSession.session_date == session_date)
    if status_filter:
        query = query.where(Attendance.status == status_filter)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = db.scalars(query.order_by(AttendanceSession.session_date.desc(), Attendance.check_in_time.desc().nullslast(), Attendance.id.desc())
                      .limit(limit).offset(offset)).unique().all()
    return AttendancePage(items=[_row_read(row) for row in rows], total=total, limit=limit, offset=offset)


@router.get("/{attendance_id}", response_model=AttendanceRead, dependencies=[VIEWERS])
def get_attendance(attendance_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _row_read(_get_attendance(db, attendance_id, user))


@router.get("/{attendance_id}/audit", response_model=list[AttendanceAuditRead], dependencies=[VIEWERS])
def get_attendance_audit(attendance_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _get_attendance(db, attendance_id, user)
    return db.scalars(select(AttendanceAuditLog).where(AttendanceAuditLog.attendance_id == attendance_id)
                      .order_by(AttendanceAuditLog.created_at.desc(), AttendanceAuditLog.id.desc())).all()


def _update_record(row: Attendance, status_value: str, check_in_time, notes, reason, db: Session, user: User):
    old_status, old_method = row.status, row.recognition_method
    # Preserve the captured check-in unless a new timestamp is explicitly supplied.
    if check_in_time is not None:
        row.check_in_time = check_in_time
    row.status = status_value
    row.recognition_method = "manual"
    row.confidence_score = None
    row.recorded_by = user.id
    row.notes = notes
    _audit(db, row, user, "updated", old_status, old_method, reason)
    db.commit()
    db.refresh(row)
    return row


@router.put("/{attendance_id}", response_model=AttendanceRead, dependencies=[MANAGERS])
def update_attendance(attendance_id: int, payload: AttendanceUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = _get_attendance(db, attendance_id, user)
    row = _update_record(row, payload.status, payload.check_in_time, payload.notes, payload.reason, db, user)
    return _row_read(_get_attendance(db, row.id, user))


@router.patch("/{attendance_id}/status", response_model=AttendanceRead, dependencies=[MANAGERS])
def update_attendance_status(attendance_id: int, payload: AttendanceStatusUpdate,
                             db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = _get_attendance(db, attendance_id, user)
    row = _update_record(row, payload.status, None, row.notes, payload.reason, db, user)
    return _row_read(_get_attendance(db, row.id, user))


@student_router.get("/{student_id}/attendance-history", response_model=AttendancePage, dependencies=[VIEWERS])
def student_attendance_history(student_id: int, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    if user.role == "teacher":
        _assert_classroom_access(db, student.classroom_id or -1, user)
    query = select(Attendance).where(Attendance.student_id == student_id).options(
        joinedload(Attendance.student), joinedload(Attendance.recorder),
        joinedload(Attendance.session).joinedload(AttendanceSession.classroom))
    total = db.scalar(select(func.count(Attendance.id)).where(Attendance.student_id == student_id)) or 0
    rows = db.scalars(query.order_by(Attendance.created_at.desc(), Attendance.id.desc()).limit(limit).offset(offset)).unique().all()
    return AttendancePage(items=[_row_read(row) for row in rows], total=total, limit=limit, offset=offset)


def _unmarked_query(db: Session, item: AttendanceSession):
    return (select(Student).outerjoin(Attendance, (Attendance.student_id == Student.id) & (Attendance.session_id == item.id))
            .where(Student.classroom_id == item.classroom_id, Student.status == "active", Attendance.id.is_(None)))


@session_tools_router.get("/{session_id}/unmarked-students", response_model=UnmarkedStudents, dependencies=[SESSION_MANAGERS])
def unmarked_students(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = _session(db, session_id, user)
    if item.status != "completed":
        raise HTTPException(status_code=409, detail="Unmarked students can be finalized only after the session is completed")
    if item.finalized_at:
        return UnmarkedStudents(session_id=session_id, finalized=True, items=[], total=0)
    rows = db.scalars(_unmarked_query(db, item).order_by(Student.last_name, Student.first_name)).all()
    items = [UnmarkedStudent(id=s.id, student_code=s.student_code,
                             full_name=" ".join(x for x in (s.first_name, s.middle_name, s.last_name) if x)) for s in rows]
    return UnmarkedStudents(session_id=session_id, finalized=False, items=items, total=len(items))


@session_tools_router.post("/{session_id}/finalize", response_model=FinalizeAttendanceResponse, dependencies=[SESSION_MANAGERS])
def finalize_session(session_id: int, payload: FinalizeAttendanceRequest,
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = db.scalar(select(AttendanceSession).with_for_update().where(AttendanceSession.id == session_id))
    if item is None:
        raise HTTPException(status_code=404, detail="Attendance session not found")
    _assert_classroom_access(db, item.classroom_id, user)
    if item.status != "completed":
        raise HTTPException(status_code=409, detail="Only completed sessions can be finalized")
    if item.finalized_at is not None:
        return FinalizeAttendanceResponse(session_id=session_id, finalized=True, already_finalized=True, absent_records_created=0)
    if not payload.confirm_absent:
        raise HTTPException(status_code=422, detail="Review unmarked students and confirm before marking them absent")
    candidates = _unmarked_query(db, item).with_only_columns(Student.id).subquery()
    inserted = db.execute(insert(Attendance).from_select(
        ["student_id", "session_id", "status", "recognition_method", "recorded_by", "notes"],
        select(candidates.c.id, literal(session_id), literal("absent"), literal("manual"),
               literal(user.id), literal("Session finalized by authorized user")),
    ).on_conflict_do_nothing(constraint="uq_attendance_student_session")
      .returning(Attendance.id, Attendance.status, Attendance.recognition_method)).all()
    now = datetime.now(timezone.utc)
    for attendance_id, status_value, method in inserted:
        db.add(AttendanceAuditLog(attendance_id=attendance_id, changed_by=user.id, action="finalized",
                                  old_status=None, new_status=status_value, old_recognition_method=None,
                                  new_recognition_method=method, reason="Session finalized; student had no attendance record."))
    item.finalized_at, item.finalized_by = now, user.id
    db.commit()
    return FinalizeAttendanceResponse(session_id=session_id, finalized=True, already_finalized=False,
                                      absent_records_created=len(inserted))
