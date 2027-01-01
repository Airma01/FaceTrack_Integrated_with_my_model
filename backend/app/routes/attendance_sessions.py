from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.dependencies import get_current_user, require_roles
from app.database import get_db
from app.models import Attendance, AttendanceSession, Classroom, Student, User
from app.schemas.attendance import AttendancePage
from app.schemas.attendance_session import (AttendanceSessionCreate, AttendanceSessionPage,
                                            AttendanceSessionRead, AttendanceSessionUpdate, AttendanceSummary,
                                            RecognitionStatistics)
from app.services.attendance_recognition_service import read_session_for_user, recognize_frame
from app.routes.attendance import _row_read

router = APIRouter(prefix="/attendance-sessions", tags=["attendance-sessions"])
classroom_router = APIRouter(prefix="/classrooms", tags=["attendance-sessions"])
MANAGERS = Depends(require_roles("admin", "teacher"))
VIEWERS = Depends(require_roles("admin", "teacher", "operator"))


def visible_query(user: User):
    query = select(AttendanceSession).options(joinedload(AttendanceSession.classroom), joinedload(AttendanceSession.creator))
    if user.role == "teacher":
        query = query.join(Classroom, AttendanceSession.classroom_id == Classroom.id).where(Classroom.teacher_id == user.id)
    return query


def get_session(db: Session, session_id: int, user: User) -> AttendanceSession:
    item = db.scalar(visible_query(user).where(AttendanceSession.id == session_id))
    if item is None:
        raise HTTPException(status_code=404, detail="Attendance session not found")
    return item


def assert_teacher_can_manage(db: Session, classroom_id: int, user: User):
    if user.role == "teacher":
        room = db.get(Classroom, classroom_id)
        if room is None or room.teacher_id != user.id:
            raise HTTPException(status_code=403, detail="Teachers can manage sessions only for assigned classrooms")


def session_read(item: AttendanceSession):
    result = AttendanceSessionRead.model_validate(item)
    result.classroom_name = f"{item.classroom.class_name} · {item.classroom.section}" if item.classroom else None
    result.creator_name = item.creator.full_name if item.creator else None
    return result


def commit(db: Session, item: AttendanceSession):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Attendance session could not be saved") from exc
    db.refresh(item)
    return item


@router.post("", response_model=AttendanceSessionRead, status_code=201, dependencies=[MANAGERS])
def create_session(payload: AttendanceSessionCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    classroom = db.get(Classroom, payload.classroom_id)
    if classroom is None:
        raise HTTPException(status_code=422, detail="classroom_id does not refer to an existing classroom")
    if not classroom.is_active:
        raise HTTPException(status_code=409, detail="Cannot create a session for an inactive classroom")
    assert_teacher_can_manage(db, classroom.id, user)
    item = AttendanceSession(**payload.model_dump(), created_by=user.id)
    db.add(item)
    return session_read(commit(db, item))


def list_query(db, user, classroom_id, session_date, status_filter):
    query = visible_query(user)
    if classroom_id is not None:
        query = query.where(AttendanceSession.classroom_id == classroom_id)
    if session_date is not None:
        query = query.where(AttendanceSession.session_date == session_date)
    if status_filter:
        query = query.where(AttendanceSession.status == status_filter)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    return query, total


@router.get("", response_model=AttendanceSessionPage, dependencies=[VIEWERS])
def list_sessions(classroom_id: int | None = None, session_date: date | None = None,
                  status_filter: str | None = Query(default=None, alias="status"),
                  limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if status_filter and status_filter not in {"scheduled", "active", "completed", "cancelled"}:
        raise HTTPException(status_code=422, detail="status must be scheduled, active, completed or cancelled")
    query, total = list_query(db, user, classroom_id, session_date, status_filter)
    items = db.scalars(query.order_by(AttendanceSession.session_date.desc(), AttendanceSession.start_time.desc())
                       .limit(limit).offset(offset)).unique().all()
    return AttendanceSessionPage(items=[session_read(item) for item in items], total=total, limit=limit, offset=offset)


@router.get("/{session_id}", response_model=AttendanceSessionRead, dependencies=[VIEWERS])
def read_session(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return session_read(get_session(db, session_id, user))


@router.put("/{session_id}", response_model=AttendanceSessionRead, dependencies=[MANAGERS])
def update_session(session_id: int, payload: AttendanceSessionUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = get_session(db, session_id, user)
    assert_teacher_can_manage(db, item.classroom_id, user)
    if item.status != "scheduled":
        raise HTTPException(status_code=409, detail="Only scheduled sessions can be edited")
    values = payload.model_dump(exclude_unset=True)
    start = values.get("start_time", item.start_time)
    end = values.get("end_time", item.end_time)
    if any(v is not None and v.utcoffset() is None for k, v in values.items() if k in {"start_time", "end_time"}):
        raise HTTPException(status_code=422, detail="Session times must include a timezone")
    if start is not None and end is not None and end <= start:
        raise HTTPException(status_code=422, detail="end_time must be later than start_time")
    for key, value in values.items():
        setattr(item, key, value)
    return session_read(commit(db, item))


def transition(session_id, expected, target, db, user):
    item = get_session(db, session_id, user)
    assert_teacher_can_manage(db, item.classroom_id, user)
    if item.status != expected:
        raise HTTPException(status_code=409, detail=f"Only {expected} sessions can be {target}")
    item.status = target
    return session_read(commit(db, item))


@router.patch("/{session_id}/start", response_model=AttendanceSessionRead, dependencies=[MANAGERS])
def start_session(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return transition(session_id, "scheduled", "active", db, user)


@router.patch("/{session_id}/complete", response_model=AttendanceSessionRead, dependencies=[MANAGERS])
def complete_session(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return transition(session_id, "active", "completed", db, user)


@router.patch("/{session_id}/cancel", response_model=AttendanceSessionRead, dependencies=[MANAGERS])
def cancel_session(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = get_session(db, session_id, user)
    assert_teacher_can_manage(db, item.classroom_id, user)
    if item.status not in {"scheduled", "active"}:
        raise HTTPException(status_code=409, detail="Only scheduled or active sessions can be cancelled")
    item.status = "cancelled"
    return session_read(commit(db, item))


@router.get("/{session_id}/summary", response_model=AttendanceSummary, dependencies=[VIEWERS])
def session_summary(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = get_session(db, session_id, user)
    counts = dict(db.execute(select(Attendance.status, func.count(Attendance.id)).where(Attendance.session_id == session_id).group_by(Attendance.status)).all())
    students = db.scalar(select(func.count(Student.id)).where(Student.classroom_id == item.classroom_id)) or 0
    return AttendanceSummary(session_id=session_id, classroom_id=item.classroom_id, enrolled_students=students,
                             recorded=sum(counts.values()), present=counts.get("present", 0), late=counts.get("late", 0),
                             absent=counts.get("absent", 0), excused=counts.get("excused", 0),
                             recognized_face_count=item.recognized_face_count,
                             unknown_face_count=item.unknown_face_count,
                             low_confidence_face_count=item.low_confidence_face_count,
                             invalid_face_count=item.invalid_face_count, finalized_at=item.finalized_at)


@router.post("/{session_id}/recognize", dependencies=[Depends(require_roles("admin", "teacher"))])
def recognize_attendance_frame(session_id: int, file: UploadFile = File(...),
                               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if file.content_type not in {"image/jpeg", "image/png"}:
        raise HTTPException(status_code=415, detail="Only JPEG and PNG frames are accepted")
    try:
        content = file.file.read(get_settings().max_attendance_frame_bytes + 1)
    finally:
        file.file.close()
    if len(content) > get_settings().max_attendance_frame_bytes:
        raise HTTPException(status_code=413, detail="Frame exceeds the configured image size limit")
    return recognize_frame(db, session_id, user, content)


@router.get("/{session_id}/live-results", response_model=AttendancePage, dependencies=[VIEWERS])
def live_attendance_results(session_id: int, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                            db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    read_session_for_user(db, session_id, user)
    query = select(Attendance).where(Attendance.session_id == session_id).options(
        joinedload(Attendance.student), joinedload(Attendance.recorder),
        joinedload(Attendance.session).joinedload(AttendanceSession.classroom))
    total = db.scalar(select(func.count(Attendance.id)).where(Attendance.session_id == session_id)) or 0
    rows = db.scalars(query.order_by(Attendance.check_in_time.desc().nullslast(), Attendance.id.desc())
                      .limit(limit).offset(offset)).unique().all()
    return AttendancePage(items=[_row_read(row) for row in rows], total=total, limit=limit, offset=offset)


@router.get("/{session_id}/attendance", response_model=AttendancePage, dependencies=[VIEWERS])
def session_attendance(session_id: int, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                       db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return live_attendance_results(session_id, limit, offset, db, user)


@router.get("/{session_id}/recognition-statistics", response_model=RecognitionStatistics, dependencies=[VIEWERS])
def recognition_statistics(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = read_session_for_user(db, session_id, user)
    total_students = db.scalar(select(func.count(Student.id)).where(
        Student.classroom_id == item.classroom_id, Student.status == "active")) or 0
    recognized_students = db.scalar(select(func.count(func.distinct(Attendance.student_id))).where(
        Attendance.session_id == session_id, Attendance.recognition_method == "face_recognition")) or 0
    present_students = db.scalar(select(func.count(func.distinct(Attendance.student_id))).where(
        Attendance.session_id == session_id, Attendance.status == "present")) or 0
    late_students = db.scalar(select(func.count(func.distinct(Attendance.student_id))).where(
        Attendance.session_id == session_id, Attendance.status == "late")) or 0
    excused_students = db.scalar(select(func.count(func.distinct(Attendance.student_id))).where(
        Attendance.session_id == session_id, Attendance.status == "excused")) or 0
    settings = get_settings()
    return RecognitionStatistics(session_id=session_id, classroom_id=item.classroom_id,
        total_students=total_students, recognized_students=recognized_students,
        present_students=present_students, late_students=late_students,
        absent_students=max(0, total_students - present_students - late_students - excused_students),
        unknown_faces_detected=item.unknown_face_count, low_confidence_faces=item.low_confidence_face_count,
        invalid_faces=item.invalid_face_count, metric="cosine_similarity",
        threshold=settings.face_cosine_threshold, threshold_validated=settings.face_threshold_validated)


@classroom_router.get("/{classroom_id}/attendance-sessions", response_model=AttendanceSessionPage,
                      dependencies=[VIEWERS])
def classroom_sessions_from_router(classroom_id: int, session_date: date | None = None,
                                   status_filter: str | None = Query(default=None, alias="status"),
                                   limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                                   db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if db.get(Classroom, classroom_id) is None:
        raise HTTPException(status_code=404, detail="Classroom not found")
    query, total = list_query(db, user, classroom_id, session_date, status_filter)
    items = db.scalars(query.order_by(AttendanceSession.session_date.desc(), AttendanceSession.start_time.desc())
                       .limit(limit).offset(offset)).unique().all()
    return AttendanceSessionPage(items=[session_read(item) for item in items], total=total, limit=limit, offset=offset)
