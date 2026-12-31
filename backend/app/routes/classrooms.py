from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.dependencies import get_current_user, require_roles
from app.database import get_db
from app.models import Classroom, Student, User
from app.schemas.classroom import (ClassroomCreate, ClassroomPage, ClassroomRead, ClassroomStatus,
                                   ClassroomUpdate, TeacherAssignment, TeacherBrief)
from app.schemas.student import ClassroomChoice, StudentPage, StudentRead

router = APIRouter(prefix="/classrooms", tags=["classrooms"])


def visible_classroom_query(user: User):
    query = select(Classroom).options(joinedload(Classroom.teacher))
    if user.role == "teacher":
        query = query.where(Classroom.teacher_id == user.id)
    return query


def get_visible_classroom(db: Session, classroom_id: int, user: User) -> Classroom:
    room = db.scalar(visible_classroom_query(user).where(Classroom.id == classroom_id))
    if room is None:
        raise HTTPException(status_code=404, detail="Classroom not found")
    return room


def validate_teacher(db: Session, teacher_id: int | None):
    if teacher_id is None:
        return
    teacher = db.get(User, teacher_id)
    if teacher is None or teacher.role != "teacher" or not teacher.is_active:
        raise HTTPException(status_code=422, detail="teacher_id must identify an active teacher")


def save_room(db: Session, room: Classroom):
    # New instances must be attached before commit; update callers already pass
    # persistent instances, for which Session.add() is a harmless no-op.
    db.add(room)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A classroom with this class name, section and academic year already exists") from exc
    db.refresh(room)
    return room


@router.get("/choices", response_model=list[ClassroomChoice])
def classroom_choices(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = select(Classroom).where(Classroom.is_active.is_(True)).order_by(Classroom.class_name, Classroom.section, Classroom.academic_year)
    if user.role == "teacher":
        query = query.where(Classroom.teacher_id == user.id)
    rooms = db.scalars(query).all()
    return [ClassroomChoice(id=room.id, label=f"{room.class_name} · {room.section} · {room.academic_year}") for room in rooms]


@router.get("/teachers", response_model=list[TeacherBrief], dependencies=[Depends(require_roles("admin"))])
def list_teachers(db: Session = Depends(get_db)):
    return db.scalars(select(User).where(User.role == "teacher", User.is_active.is_(True)).order_by(User.full_name)).all()


@router.get("", response_model=ClassroomPage, dependencies=[Depends(require_roles("admin", "teacher", "operator"))])
def list_classrooms(q: str | None = None, academic_year: str | None = None, active: bool | None = None,
                    limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = visible_classroom_query(user)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.where(or_(Classroom.class_name.ilike(pattern), Classroom.section.ilike(pattern)))
    if academic_year:
        query = query.where(Classroom.academic_year == academic_year)
    if active is not None:
        query = query.where(Classroom.is_active.is_(active))
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    items = db.scalars(query.order_by(Classroom.academic_year.desc(), Classroom.class_name, Classroom.section)
                       .limit(limit).offset(offset)).unique().all()
    return ClassroomPage(items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=ClassroomRead, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles("admin"))])
def create_classroom(payload: ClassroomCreate, db: Session = Depends(get_db)):
    validate_teacher(db, payload.teacher_id)
    return save_room(db, Classroom(**payload.model_dump()))


@router.get("/{classroom_id}", response_model=ClassroomRead, dependencies=[Depends(require_roles("admin", "teacher", "operator"))])
def get_classroom(classroom_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return get_visible_classroom(db, classroom_id, user)


@router.put("/{classroom_id}", response_model=ClassroomRead, dependencies=[Depends(require_roles("admin"))])
def update_classroom(classroom_id: int, payload: ClassroomUpdate, db: Session = Depends(get_db)):
    room = db.get(Classroom, classroom_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Classroom not found")
    values = payload.model_dump(exclude_unset=True)
    if "teacher_id" in values:
        validate_teacher(db, values["teacher_id"])
    for key, value in values.items():
        setattr(room, key, value)
    return save_room(db, room)


@router.patch("/{classroom_id}/status", response_model=ClassroomRead, dependencies=[Depends(require_roles("admin"))])
def set_classroom_status(classroom_id: int, payload: ClassroomStatus, db: Session = Depends(get_db)):
    room = db.get(Classroom, classroom_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Classroom not found")
    room.is_active = payload.is_active
    return save_room(db, room)


@router.get("/{classroom_id}/students", response_model=StudentPage, dependencies=[Depends(require_roles("admin", "teacher", "operator"))])
def classroom_students(classroom_id: int, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                       db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    get_visible_classroom(db, classroom_id, user)
    query = select(Student).options(joinedload(Student.classroom)).where(Student.classroom_id == classroom_id)
    total = db.scalar(select(func.count()).select_from(Student).where(Student.classroom_id == classroom_id)) or 0
    students = db.scalars(query.order_by(Student.last_name, Student.first_name).limit(limit).offset(offset)).unique().all()
    return StudentPage(items=students, total=total, limit=limit, offset=offset)


@router.get("/{classroom_id}/teachers", response_model=list[TeacherBrief], dependencies=[Depends(require_roles("admin", "teacher", "operator"))])
def classroom_teachers(classroom_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    room = get_visible_classroom(db, classroom_id, user)
    return [room.teacher] if room.teacher else []


@router.put("/{classroom_id}/teacher", response_model=ClassroomRead, dependencies=[Depends(require_roles("admin"))])
def assign_teacher(classroom_id: int, payload: TeacherAssignment, db: Session = Depends(get_db)):
    room = db.get(Classroom, classroom_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Classroom not found")
    validate_teacher(db, payload.teacher_id)
    room.teacher_id = payload.teacher_id
    return save_room(db, room)
