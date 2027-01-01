from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.database import get_db
from app.models import FaceEmbedding, Student, User
from app.routes.student import get_visible_student
from app.ai.pipeline import get_model_version
from app.services.face_service import create_embedding, detect_faces, new_face_embedding

router = APIRouter(prefix="/students", tags=["face-enrollment"])
detection_router = APIRouter(prefix="/face", tags=["face-detection"])
enroll_roles = Depends(require_roles("admin", "teacher"))


class DetectedFace(BaseModel):
    bbox: list[float]
    landmarks: list[list[float]] | None = None
    confidence: float | None


class FaceDetectionResponse(BaseModel):
    coordinate_space: str
    image_width: int
    image_height: int
    faces: list[DetectedFace]


class FaceEnrollmentMetadata(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    model_version: str
    is_active: bool
    created_at: datetime
    consented_at: datetime | None
    deactivated_at: datetime | None


class FaceEnrollmentStatus(BaseModel):
    student_id: int
    has_active_enrollment: bool
    active_count: int
    compatible_count: int


def _student(db: Session, student_id: int, user: User) -> Student:
    return get_visible_student(db, student_id, user)


def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    if file.content_type not in {"image/jpeg", "image/png"}:
        raise HTTPException(status_code=415, detail="Only JPEG and PNG images are accepted")
    try:
        content = file.file.read(max_bytes + 1)
    finally:
        file.file.close()
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail="Face image exceeds the upload size limit")
    return content


@detection_router.post("/detect", response_model=FaceDetectionResponse, dependencies=[enroll_roles])
def detect_face_frame(file: UploadFile = File(...)):
    from app.core.config import get_settings
    image_bytes = _read_upload(file, get_settings().max_face_image_bytes)
    return detect_faces(image_bytes)


def _enroll(student_id: int, file: UploadFile, consent_confirmed: bool, db: Session, user: User):
    if not consent_confirmed:
        raise HTTPException(status_code=422, detail="Student or authorized guardian consent is required before enrollment")
    student = _student(db, student_id, user)
    if student.status != "active":
        raise HTTPException(status_code=409, detail="Archived students cannot be enrolled")
    from app.core.config import get_settings
    image_bytes = _read_upload(file, get_settings().max_face_image_bytes)
    encrypted, version = create_embedding(image_bytes)
    row = new_face_embedding(student.id, encrypted, version, user.id)
    # Replace prior enrollments from this exact preprocessing version only.
    # Keep other-version rows active for a possible detector rollback; galleries
    # always filter by the exact current model_version and never mix these rows.
    old_rows = db.scalars(select(FaceEmbedding).where(FaceEmbedding.student_id == student.id,
        FaceEmbedding.is_active.is_(True), FaceEmbedding.model_version == version)).all()
    for old in old_rows:
        old.is_active = False
        old.deactivated_at = datetime.now(timezone.utc)
    db.add(row)
    try:
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        raise
    return {"message": "Face enrollment successful", "enrollment": FaceEnrollmentMetadata.model_validate(row)}


@router.post("/{student_id}/enroll-face", status_code=201, dependencies=[enroll_roles])
def enroll_face(student_id: int, file: UploadFile = File(...), consent_confirmed: bool = Form(...),
                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _enroll(student_id, file, consent_confirmed, db, user)


@router.post("/{student_id}/enroll-face/camera", status_code=201, dependencies=[enroll_roles])
def enroll_face_camera(student_id: int, file: UploadFile = File(...), consent_confirmed: bool = Form(...),
                       db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _enroll(student_id, file, consent_confirmed, db, user)


@router.get("/{student_id}/face-enrollment-status", response_model=FaceEnrollmentStatus,
            dependencies=[Depends(require_roles("admin", "teacher", "operator"))])
def face_enrollment_status(student_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _student(db, student_id, user)
    active_count = db.scalar(select(func.count(FaceEmbedding.id)).where(FaceEmbedding.student_id == student_id,
                                                                       FaceEmbedding.is_active.is_(True))) or 0
    compatible_count = db.scalar(select(func.count(FaceEmbedding.id)).where(
        FaceEmbedding.student_id == student_id, FaceEmbedding.is_active.is_(True),
        FaceEmbedding.model_version == get_model_version())) or 0
    return FaceEnrollmentStatus(student_id=student_id, has_active_enrollment=active_count > 0,
                                active_count=active_count, compatible_count=compatible_count)


@router.get("/{student_id}/face-enrollments", response_model=list[FaceEnrollmentMetadata],
            dependencies=[Depends(require_roles("admin", "teacher", "operator"))])
def list_face_enrollments(student_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _student(db, student_id, user)
    return db.scalars(select(FaceEmbedding).where(FaceEmbedding.student_id == student_id)
                      .order_by(FaceEmbedding.created_at.desc(), FaceEmbedding.id.desc())).all()


@router.delete("/{student_id}/face-enrollments/{embedding_id}", response_model=FaceEnrollmentMetadata,
               dependencies=[enroll_roles])
def deactivate_face_enrollment(student_id: int, embedding_id: int,
                               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _student(db, student_id, user)
    row = db.scalar(select(FaceEmbedding).where(FaceEmbedding.id == embedding_id,
                                                FaceEmbedding.student_id == student_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Face enrollment not found")
    if row.is_active:
        row.is_active = False
        row.deactivated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
    return row
