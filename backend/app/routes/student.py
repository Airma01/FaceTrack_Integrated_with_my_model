from io import BytesIO
from pathlib import Path
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.dependencies import get_current_user, require_roles
from app.database import get_db
from app.models import Classroom, Student, User
from app.schemas.student import StudentCreate, StudentPage, StudentRead, StudentStatusUpdate, StudentUpdate

router = APIRouter(prefix="/students", tags=["students"])
view_roles = Depends(require_roles("admin", "teacher", "operator"))
edit_roles = Depends(require_roles("admin"))
ALLOWED_IMAGE_TYPES = {"image/jpeg": "JPEG", "image/png": "PNG"}


def student_query_for_user(user: User):
    query = select(Student).options(joinedload(Student.classroom))
    if user.role == "teacher":
        query = query.join(Classroom, Student.classroom_id == Classroom.id).where(Classroom.teacher_id == user.id)
    return query


def get_visible_student(db: Session, student_id: int, user: User) -> Student:
    student = db.scalar(student_query_for_user(user).where(Student.id == student_id))
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    return student


def check_classroom(db: Session, classroom_id: int | None) -> None:
    if classroom_id is not None and db.get(Classroom, classroom_id) is None:
        raise HTTPException(status_code=422, detail="classroom_id does not refer to an existing classroom")


def commit_student(db: Session, student: Student) -> Student:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="student_code is already in use or the classroom reference is invalid") from exc
    db.refresh(student)
    return student


def photo_root() -> Path:
    configured = Path(get_settings().student_photo_dir)
    root = configured if configured.is_absolute() else Path(__file__).resolve().parents[2] / configured
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


@router.get("/search", response_model=StudentPage, dependencies=[view_roles])
def search_students(q: str = Query(min_length=1), limit: int = Query(25, ge=1, le=100),
                    offset: int = Query(0, ge=0), db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    return list_students(q=q, limit=limit, offset=offset, db=db, user=user)


@router.get("", response_model=StudentPage, dependencies=[view_roles])
def list_students(q: str | None = None, classroom_id: int | None = None, status_filter: str | None = Query(default=None, alias="status"),
                  limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if status_filter is not None and status_filter not in {"active", "archived"}:
        raise HTTPException(status_code=422, detail="status must be active or archived")
    base = student_query_for_user(user)
    if classroom_id is not None:
        base = base.where(Student.classroom_id == classroom_id)
    if status_filter:
        base = base.where(Student.status == status_filter)
    if q:
        pattern = f"%{q.strip()}%"
        base = base.where(or_(Student.student_code.ilike(pattern),
                              func.concat_ws(" ", Student.first_name, Student.middle_name, Student.last_name).ilike(pattern)))
    count_query = select(func.count()).select_from(base.order_by(None).subquery())
    total = db.scalar(count_query) or 0
    items = db.scalars(base.order_by(Student.last_name, Student.first_name, Student.id).limit(limit).offset(offset)).unique().all()
    return StudentPage(items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=StudentRead, status_code=status.HTTP_201_CREATED, dependencies=[edit_roles])
def create_student(payload: StudentCreate, db: Session = Depends(get_db)):
    check_classroom(db, payload.classroom_id)
    student = Student(**payload.model_dump())
    db.add(student)
    return commit_student(db, student)


@router.get("/{student_id}", response_model=StudentRead, dependencies=[view_roles])
def get_student(student_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return get_visible_student(db, student_id, user)


@router.put("/{student_id}", response_model=StudentRead, dependencies=[edit_roles])
def update_student(student_id: int, payload: StudentUpdate, db: Session = Depends(get_db)):
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    values = payload.model_dump(exclude_unset=True)
    if "classroom_id" in values:
        check_classroom(db, values["classroom_id"])
    for key, value in values.items():
        if key == "email" and value is not None:
            value = str(value).lower()
        setattr(student, key, value)
    return commit_student(db, student)


@router.patch("/{student_id}/status", response_model=StudentRead, dependencies=[edit_roles])
def update_student_status(student_id: int, payload: StudentStatusUpdate, db: Session = Depends(get_db)):
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    student.status = payload.status
    return commit_student(db, student)


@router.post("/{student_id}/photo", response_model=StudentRead, status_code=status.HTTP_200_OK, dependencies=[edit_roles])
def upload_student_photo(student_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=415, detail="Only JPEG and PNG photos are accepted")
    content = file.file.read(get_settings().max_photo_size_bytes + 1)
    file.file.close()
    if not content:
        raise HTTPException(status_code=422, detail="Photo file is empty")
    if len(content) > get_settings().max_photo_size_bytes:
        raise HTTPException(status_code=413, detail="Photo exceeds the 5 MiB upload limit")
    try:
        image = Image.open(BytesIO(content))
        actual_format = image.format
        if actual_format not in {"JPEG", "PNG"} or actual_format != ALLOWED_IMAGE_TYPES[file.content_type]:
            raise HTTPException(status_code=415, detail="Photo content does not match an accepted image type")
        if image.width > 8000 or image.height > 8000 or image.width * image.height > 25_000_000:
            raise HTTPException(status_code=422, detail="Photo dimensions are too large")
        image.verify()
        image = ImageOps.exif_transpose(Image.open(BytesIO(content)))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(status_code=422, detail="Uploaded file is not a valid image") from exc

    image_format = ALLOWED_IMAGE_TYPES[file.content_type]
    extension = ".jpg" if image_format == "JPEG" else ".png"
    new_name = f"{uuid.uuid4().hex}{extension}"
    root = photo_root()
    new_path = (root / new_name).resolve()
    if new_path.parent != root:
        raise HTTPException(status_code=400, detail="Invalid photo path")
    if image_format == "JPEG":
        image = image.convert("RGB")
    image.save(new_path, format=image_format, optimize=True)

    old_name = student.photo_path
    student.photo_path = new_name
    try:
        db.commit()
    except Exception:
        db.rollback()
        new_path.unlink(missing_ok=True)
        raise
    db.refresh(student)
    if old_name and Path(old_name).name == old_name:
        old_path = (root / old_name).resolve()
        if old_path.parent == root:
            old_path.unlink(missing_ok=True)
    return student


@router.get("/{student_id}/photo", dependencies=[view_roles])
def get_student_photo(student_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    student = get_visible_student(db, student_id, user)
    if not student.photo_path or Path(student.photo_path).name != student.photo_path:
        raise HTTPException(status_code=404, detail="Student photo not found")
    root = photo_root()
    path = (root / student.photo_path).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(status_code=404, detail="Student photo not found")
    media_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(path, media_type=media_type, filename="student-photo" + path.suffix.lower())
