"""Bounded frame recognition and race-safe attendance insertion."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import logging
import threading
import time

import cv2
import numpy as np
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models import Attendance, AttendanceSession, Classroom, FaceEmbedding, Student, User
from app.ai.pipeline import MAX_FACES_PER_FRAME, embed_face, embed_faces, get_model_version, get_models
from app.services.face_service import decrypt_embedding

_throttle_lock = threading.Lock()
_last_frame_at: dict[tuple[int, int], float] = {}
_gallery_lock = threading.Lock()
_gallery_cache: dict[tuple[object, int, str], tuple[tuple, dict[int, list[np.ndarray]], dict[int, dict]]] = {}
logger = logging.getLogger(__name__)


def _throttle(session_id: int, user_id: int) -> None:
    interval = get_settings().recognition_min_interval_ms / 1000
    if interval <= 0:
        return
    now = time.monotonic()
    key = (session_id, user_id)
    with _throttle_lock:
        previous = _last_frame_at.get(key)
        if previous is not None and now - previous < interval:
            raise HTTPException(status_code=429, detail="Frame rate limit exceeded; wait before sending another frame")
        _last_frame_at[key] = now
        if len(_last_frame_at) > 4096:
            expired = now - max(10, interval * 20)
            for old_key, value in list(_last_frame_at.items()):
                if value < expired:
                    _last_frame_at.pop(old_key, None)


def _gallery_diagnostics(db: Session, classroom_id: int, model_version: str) -> dict[str, int]:
    """Return aggregate enrollment counts only; never include student IDs or vectors."""
    active_students = db.scalar(select(func.count(Student.id)).where(
        Student.classroom_id == classroom_id, Student.status == "active")) or 0
    active_student = Student.status == "active"
    in_class = Student.classroom_id == classroom_id
    active_embedding = FaceEmbedding.is_active.is_(True)
    values = db.execute(select(
        func.coalesce(func.sum(case((active_student & in_class & active_embedding, 1), else_=0)), 0),
        func.coalesce(func.sum(case((active_student & in_class & active_embedding &
                                    (FaceEmbedding.model_version == model_version), 1), else_=0)), 0),
        func.coalesce(func.sum(case((active_student & in_class & active_embedding &
                                    (FaceEmbedding.model_version != model_version), 1), else_=0)), 0),
        func.coalesce(func.sum(case((active_student & in_class & FaceEmbedding.is_active.is_(False), 1), else_=0)), 0),
        func.coalesce(func.sum(case((active_student & (~in_class | Student.classroom_id.is_(None)) &
                                    active_embedding, 1), else_=0)), 0),
        func.coalesce(func.sum(case(((Student.status != "active") & active_embedding, 1), else_=0)), 0),
    ).select_from(FaceEmbedding).join(Student, Student.id == FaceEmbedding.student_id)).one()
    return {
        "active_students_in_classroom": int(active_students),
        "active_embeddings_in_classroom": int(values[0]),
        "compatible_active_embeddings_in_classroom": int(values[1]),
        "model_mismatch_active_embeddings_in_classroom": int(values[2]),
        "inactive_embeddings_in_classroom": int(values[3]),
        "active_embeddings_outside_classroom": int(values[4]),
        "active_embeddings_for_inactive_students": int(values[5]),
    }


def _empty_gallery_reason(diagnostics: dict[str, int]) -> str:
    if diagnostics["active_students_in_classroom"] == 0:
        if diagnostics["active_embeddings_outside_classroom"]:
            return ("The selected classroom has no active students. Active face enrollments outside this "
                    "classroom were excluded from recognition.")
        return "The selected classroom has no active students."
    if diagnostics["model_mismatch_active_embeddings_in_classroom"]:
        return ("No compatible face enrollment is available in this classroom. Existing active enrollment(s) "
                "use a different model version; re-enroll the student(s).")
    if diagnostics["inactive_embeddings_in_classroom"]:
        return "No active face enrollment is available in this classroom; existing enrollment(s) are inactive."
    if diagnostics["active_embeddings_outside_classroom"]:
        return ("No compatible face enrollment is available in the selected classroom. Active enrollments "
                "outside this classroom were excluded.")
    return "No active compatible face enrollment is available in the selected classroom."


def _decode_frame(content: bytes):
    settings = get_settings()
    if not content:
        raise HTTPException(status_code=422, detail="Frame image is empty")
    if len(content) > settings.max_attendance_frame_bytes:
        raise HTTPException(status_code=413, detail="Frame exceeds the configured image size limit")
    try:
        image = Image.open(BytesIO(content))
        if image.format not in {"JPEG", "PNG"}:
            raise HTTPException(status_code=415, detail="Only JPEG and PNG frames are accepted")
        image.verify()
        image = ImageOps.exif_transpose(Image.open(BytesIO(content))).convert("RGB")
        if image.width > 4000 or image.height > 4000 or image.width * image.height > 12_000_000:
            raise HTTPException(status_code=422, detail="Frame dimensions are too large")
        return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, cv2.error) as exc:
        raise HTTPException(status_code=422, detail="Frame is not a valid JPEG or PNG image") from exc


def _load_context(db: Session, session_id: int, user: User):
    query = select(AttendanceSession).options(joinedload(AttendanceSession.classroom)).where(AttendanceSession.id == session_id)
    item = db.scalar(query)
    if item is None:
        raise HTTPException(status_code=404, detail="Attendance session not found")
    if user.role == "teacher" and item.classroom.teacher_id != user.id:
        raise HTTPException(status_code=403, detail="Teachers can recognize attendance only in assigned classrooms")
    if item.status != "active":
        raise HTTPException(status_code=409, detail="Attendance can be recorded only in an active session")
    classroom_id, start_time = item.classroom_id, item.start_time
    model_version = get_model_version()
    diagnostics = _gallery_diagnostics(db, classroom_id, model_version)
    fingerprint_rows = db.execute(
        select(FaceEmbedding.id, FaceEmbedding.student_id, FaceEmbedding.created_at,
               Student.updated_at, Student.status, Student.classroom_id, Student.student_code,
               Student.first_name, Student.middle_name, Student.last_name)
        .join(Student, Student.id == FaceEmbedding.student_id)
        .where(FaceEmbedding.is_active.is_(True), FaceEmbedding.model_version == model_version,
               Student.classroom_id == classroom_id, Student.status == "active")
    ).all()
    fingerprint = tuple(tuple(row) for row in fingerprint_rows)
    cache_key = (db.get_bind(), classroom_id, model_version)
    with _gallery_lock:
        cached = _gallery_cache.get(cache_key)
    if cached is not None and cached[0] == fingerprint:
        gallery, names = cached[1], cached[2]
        logger.debug("gallery_cache_hit classroom_id=%s students=%d", classroom_id, len(gallery))
    else:
        rows = db.execute(
            select(FaceEmbedding, Student.id, Student.student_code, Student.first_name,
                   Student.middle_name, Student.last_name)
            .join(Student, Student.id == FaceEmbedding.student_id)
            .where(FaceEmbedding.is_active.is_(True), FaceEmbedding.model_version == model_version,
                   Student.classroom_id == classroom_id, Student.status == "active")
        ).all()
        gallery: dict[int, list[np.ndarray]] = {}
        names: dict[int, dict] = {}
        for embedding_row, student_id, student_code, first_name, middle_name, last_name in rows:
            try:
                vector = decrypt_embedding(bytes(embedding_row.embedding))
            except ValueError as exc:
                raise HTTPException(status_code=503, detail="A stored face enrollment cannot be read; ask an administrator to verify encryption configuration") from exc
            norm = float(np.linalg.norm(vector))
            if norm <= 1e-8 or not np.isfinite(norm):
                continue
            gallery.setdefault(student_id, []).append(vector / norm)
            names[student_id] = {"id": student_id, "student_code": student_code,
                                 "full_name": " ".join(x for x in (first_name, middle_name, last_name) if x)}
        with _gallery_lock:
            _gallery_cache[cache_key] = (fingerprint, gallery, names)
            if len(_gallery_cache) > 64:
                oldest_key = next(iter(_gallery_cache))
                if oldest_key != cache_key:
                    _gallery_cache.pop(oldest_key, None)
    loaded_embeddings = sum(map(len, gallery.values()))
    log = logger.warning if not gallery else logger.info
    log("recognition_gallery session_id=%s classroom_id=%s active_students=%d loaded_active_embeddings=%d "
        "compatible_embeddings=%d model_mismatch_embeddings=%d inactive_embeddings=%d "
        "active_embeddings_outside_classroom=%d active_embeddings_for_inactive_students=%d "
        "model_version=%s gallery_students=%d",
        session_id, classroom_id, diagnostics["active_students_in_classroom"], loaded_embeddings,
        diagnostics["compatible_active_embeddings_in_classroom"],
        diagnostics["model_mismatch_active_embeddings_in_classroom"],
        diagnostics["inactive_embeddings_in_classroom"], diagnostics["active_embeddings_outside_classroom"],
        diagnostics["active_embeddings_for_inactive_students"], model_version, len(gallery))
    if not gallery:
        logger.warning("recognition_gallery_exclusion_reason session_id=%s classroom_id=%s reason=%s",
                       session_id, classroom_id, _empty_gallery_reason(diagnostics))
    db.rollback()  # Release the read transaction/connection before CPU/GPU inference.
    return classroom_id, start_time, gallery, names, diagnostics


def _invalid(face_box, message):
    logger.info("face_match accepted=false reason=invalid_face detail=%s", message)
    return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
            "attendance_status": None, "message": message}


def _match_face(face, image_bgr, recognizer, gallery, names, threshold,
                empty_gallery_message=None, embedding=None):
    # Keep the visible rectangle roomier while embedding from the unexpanded
    # detector box so display styling cannot change recognition input.
    face_box = face.get("display_box", face["box"])
    try:
        vector = embedding if embedding is not None else embed_face(recognizer, image_bgr, face)
    except ValueError as exc:
        return _invalid(face_box, str(exc))
    except (RuntimeError, cv2.error):
        return _invalid(face_box, "Face embedding could not be generated from this image.")
    size = sum(map(len, gallery.values()))
    if not gallery:
        logger.info("face_match accepted=false similarity=none threshold=%.4f gallery_students=0 "
                    "gallery_embeddings=0 reason=empty_gallery", threshold)
        return {"bbox": face_box, "status": "unknown", "student": None, "similarity": None,
                "attendance_status": None,
                "message": empty_gallery_message or
                          "No current face enrollment in this classroom. Enroll (or re-enroll) the student's face."}
    matched = recognizer.match(vector, gallery, threshold)
    score, best_id = float(matched["similarity"]), matched["student_id"]
    logger.info("face_match accepted=%s similarity=%.6f threshold=%.4f "
                "gallery_students=%d gallery_embeddings=%d", best_id is not None,
                score, threshold, len(gallery), size)
    if best_id is None:
        return {"bbox": face_box, "status": "low_confidence", "student": None, "similarity": round(score, 6),
                "attendance_status": None,
                "message": ("No enrolled student in the selected classroom passed the configured cosine similarity "
                            "threshold. Enrollments from other classrooms are not searched.")}
    return {"bbox": face_box, "status": "recognized", "student": names[best_id], "student_id": best_id,
            "similarity": round(score, 6), "attendance_status": None, "message": "Student recognized."}


def _attendance_status(start_time: datetime, now: datetime) -> str:
    if start_time.tzinfo is None:
        start_time = start_time.replace(tzinfo=timezone.utc)
    grace_end = start_time + timedelta(minutes=get_settings().attendance_grace_minutes)
    return "present" if now <= grace_end else "late"


def recognize_frame(db: Session, session_id: int, user: User, content: bytes) -> dict:
    _throttle(session_id, user.id)
    image_bgr = _decode_frame(content)
    classroom_id, start_time, gallery, names, diagnostics = _load_context(db, session_id, user)
    try:
        detector, recognizer = get_models()
        # Keep recognition and attendance writes bounded to four distinct faces
        # from each submitted frame, even if a custom detector allows more.
        detected = detector.detect(image_bgr)[:MAX_FACES_PER_FRAME]
    except (FileNotFoundError, ImportError, RuntimeError, ValueError, cv2.error) as exc:
        logger.exception("recognition_model_initialization_failed session_id=%s", session_id)
        raise HTTPException(status_code=503, detail=f"Face recognition service is unavailable: {exc}") from exc

    threshold = get_settings().face_cosine_threshold
    empty_gallery_message = _empty_gallery_reason(diagnostics) if not gallery else None
    try:
        embeddings = embed_faces(recognizer, image_bgr, detected)
    except (RuntimeError, ValueError, cv2.error):
        logger.exception("recognition_batch_embedding_failed session_id=%s detected_faces=%d",
                         session_id, len(detected))
        embeddings = [(None, "Face embedding could not be generated from this image.") for _ in detected]
    results = []
    for face_index, (face, (embedding, error)) in enumerate(zip(detected, embeddings), start=1):
        logger.info("face_detection session_id=%s face_index=%d confidence=%.5f",
                    session_id, face_index, float(face.get("confidence", 0.0)))
        if error:
            result = _invalid(face.get("display_box", face["box"]), error)
        else:
            result = _match_face(face, image_bgr, recognizer, gallery, names, threshold,
                                 empty_gallery_message, embedding=embedding)
        if face.get("landmarks") is not None:
            result["landmarks"] = np.asarray(face["landmarks"], dtype=np.float32).tolist()
        results.append(result)
    logger.info("recognition_frame session_id=%s detected_faces=%d max_faces_per_frame=%d "
                "gallery_students=%d threshold=%.4f",
                session_id, len(detected), MAX_FACES_PER_FRAME, len(gallery), threshold)
    now = datetime.now(timezone.utc)
    attendance_status = _attendance_status(start_time, now)
    _record_results(db, session_id, user.id, classroom_id, attendance_status, now, results)
    return {"session_id": session_id, "classroom_id": classroom_id,
            "max_faces_per_frame": MAX_FACES_PER_FRAME, "metric": "cosine_similarity",
            "threshold": get_settings().face_cosine_threshold,
            "threshold_validated": get_settings().face_threshold_validated,
            "gallery_diagnostics": diagnostics,
            "results": results}


def _record_results(db: Session, session_id: int, user_id: int, classroom_id: int,
                    attendance_status: str, now: datetime, results: list[dict]) -> None:
    recognized = unknown = low_confidence = invalid = 0
    seen_students: set[int] = set()
    for result in results:
        if result["status"] == "unknown":
            unknown += 1
        elif result["status"] == "low_confidence":
            low_confidence += 1
        elif result["status"] == "invalid_face":
            invalid += 1
        elif result["status"] == "recognized":
            recognized += 1
            student_id = result["student_id"]
            if student_id in seen_students:
                result["status"] = "already_recorded"
                result["attendance_status"] = attendance_status
                result["message"] = "This student already has an attendance result from another face in this frame."
                continue
            seen_students.add(student_id)
            row = db.execute(
                insert(Attendance).values(student_id=student_id, session_id=session_id, status=attendance_status,
                                          check_in_time=now, recognition_method="face_recognition",
                                          confidence_score=result["similarity"], recorded_by=user_id)
                .on_conflict_do_nothing(constraint="uq_attendance_student_session")
                .returning(Attendance.id, Attendance.status)
            ).first()
            if row is None:
                existing = db.execute(select(Attendance.id, Attendance.status, Attendance.check_in_time).where(
                    Attendance.student_id == student_id, Attendance.session_id == session_id)).one()
                result["status"] = "already_recorded"
                result["attendance_status"] = existing.status
                result["check_in_time"] = existing.check_in_time.isoformat() if existing.check_in_time else None
                result["message"] = "Attendance was already recorded for this student and session."
            else:
                result["attendance_id"] = row.id
                result["attendance_status"] = row.status
                result["check_in_time"] = now.isoformat()
                result["message"] = "Attendance recorded."

    # Atomic increments keep counters correct when multiple cameras post concurrently.
    db.execute(update(AttendanceSession).where(AttendanceSession.id == session_id).values(
        recognized_face_count=AttendanceSession.recognized_face_count + recognized,
        unknown_face_count=AttendanceSession.unknown_face_count + unknown,
        low_confidence_face_count=AttendanceSession.low_confidence_face_count + low_confidence,
        invalid_face_count=AttendanceSession.invalid_face_count + invalid,
    ))
    db.commit()


def read_session_for_user(db: Session, session_id: int, user: User) -> AttendanceSession:
    item = db.scalar(select(AttendanceSession).options(joinedload(AttendanceSession.classroom)).where(
        AttendanceSession.id == session_id))
    if item is None:
        raise HTTPException(status_code=404, detail="Attendance session not found")
    if user.role == "teacher" and item.classroom.teacher_id != user.id:
        raise HTTPException(status_code=403, detail="Teachers can access only assigned classrooms")
    return item
