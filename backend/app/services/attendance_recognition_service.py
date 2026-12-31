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
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models import Attendance, AttendanceSession, Classroom, FaceEmbedding, Student, User
from app.services.face_service import MODEL_VERSION, _iou, _landmarks, _models, decrypt_embedding

_throttle_lock = threading.Lock()
_last_frame_at: dict[tuple[int, int], float] = {}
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
    rows = db.execute(
        select(FaceEmbedding, Student.id, Student.student_code, Student.first_name, Student.middle_name, Student.last_name)
        .join(Student, Student.id == FaceEmbedding.student_id)
        .where(FaceEmbedding.is_active.is_(True), FaceEmbedding.model_version == MODEL_VERSION,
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
    db.rollback()  # Release the read transaction/connection before CPU/GPU inference.
    return classroom_id, start_time, gallery, names


def _match_face(face_box, image_bgr, yunet_faces, used_landmarks, recognizer, gallery, names, threshold):
    if face_box[2] - face_box[0] < 96 or face_box[3] - face_box[1] < 96:
        return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
                "attendance_status": None, "message": "Face is too small; move closer to the camera."}
    overlaps = [(_iou(face_box, candidate["box"]), ix, candidate)
                for ix, candidate in enumerate(yunet_faces) if ix not in used_landmarks]
    if not overlaps:
        return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
                "attendance_status": None, "message": "Five facial landmarks could not be matched to this face."}
    overlap, landmark_index, landmarks = max(overlaps, key=lambda x: x[0])
    if overlap < 0.15:
        return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
                "attendance_status": None, "message": "Face alignment failed for this detection."}
    used_landmarks.add(landmark_index)
    try:
        aligned = recognizer.align(image_bgr, landmarks["landmarks"])
    except (ValueError, cv2.error):
        aligned = None
    if aligned is None or aligned.size == 0:
        return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
                "attendance_status": None, "message": "Face alignment failed for this detection."}
    if float(cv2.Laplacian(aligned, cv2.CV_64F).var()) < 25:
        return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
                "attendance_status": None, "message": "Image quality is insufficient; improve lighting and hold still."}
    try:
        vector = np.asarray(recognizer.embed(aligned), dtype=np.float32).reshape(-1)
    except (ValueError, RuntimeError, cv2.error):
        return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
                "attendance_status": None, "message": "Face embedding could not be generated from this image."}
    if vector.shape != (512,) or not np.isfinite(vector).all():
        return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
                "attendance_status": None, "message": "Recognizer returned an invalid embedding."}
    norm = float(np.linalg.norm(vector))
    if norm <= 1e-8 or not np.isfinite(norm):
        return {"bbox": face_box, "status": "invalid_face", "student": None, "similarity": None,
                "attendance_status": None, "message": "Recognizer returned an empty embedding."}
    vector = vector / norm
    if not gallery:
        logger.info("face_match accepted=false best_student_id=none similarity=none threshold=%.4f reason=empty_gallery",
                    threshold)
        return {"bbox": face_box, "status": "unknown", "student": None, "similarity": None,
                "attendance_status": None, "message": "No compatible active face enrollment exists for this classroom."}
    matched = recognizer.match(vector, gallery, threshold)
    best_candidate_id, best_score = matched["best_student_id"], matched["similarity"]
    best_id = matched["student_id"]
    if best_id is None:
        logger.info("face_match accepted=false best_student_id=%s similarity=%.6f threshold=%.4f reason=below_threshold",
                    best_candidate_id, float(best_score), threshold)
        return {"bbox": face_box, "status": "low_confidence", "student": None,
                "similarity": round(float(best_score), 6), "attendance_status": None,
                "message": "No enrolled student passed the configured cosine similarity threshold."}
    logger.info("face_match accepted=true best_student_id=%s similarity=%.6f threshold=%.4f reason=accepted",
                best_id, float(best_score), threshold)
    return {"bbox": face_box, "status": "recognized", "student": names[best_id],
            "student_id": best_id, "similarity": round(float(best_score), 6),
            "attendance_status": None, "message": "Student recognized."}


def _attendance_status(start_time: datetime, now: datetime) -> str:
    if start_time.tzinfo is None:
        start_time = start_time.replace(tzinfo=timezone.utc)
    grace_end = start_time + timedelta(minutes=get_settings().attendance_grace_minutes)
    return "present" if now <= grace_end else "late"


def recognize_frame(db: Session, session_id: int, user: User, content: bytes) -> dict:
    _throttle(session_id, user.id)
    image_bgr = _decode_frame(content)
    classroom_id, start_time, gallery, names = _load_context(db, session_id, user)
    try:
        detector, recognizer = _models()
        detected = detector.detect(image_bgr)
        yunet_faces = _landmarks(image_bgr) if detected else []
    except (FileNotFoundError, ImportError, RuntimeError, ValueError, cv2.error) as exc:
        raise HTTPException(status_code=503, detail=f"Face recognition service is unavailable: {exc}") from exc

    used_landmarks: set[int] = set()
    results = [_match_face(face["box"], image_bgr, yunet_faces, used_landmarks,
                           recognizer, gallery, names, get_settings().face_cosine_threshold)
               for face in detected]
    logger.info("recognition_frame session_id=%s detected_faces=%d eligible_gallery_students=%d threshold=%.4f",
                session_id, len(detected), len(names), get_settings().face_cosine_threshold)
    for result in results:
        if result["status"] == "invalid_face":
            logger.info("face_match accepted=false best_student_id=none similarity=none threshold=%.4f reason=invalid_face",
                        get_settings().face_cosine_threshold)
    now = datetime.now(timezone.utc)
    attendance_status = _attendance_status(start_time, now)
    _record_results(db, session_id, user.id, classroom_id, attendance_status, now, results)
    return {"session_id": session_id, "classroom_id": classroom_id, "metric": "cosine_similarity",
            "threshold": get_settings().face_cosine_threshold,
            "threshold_validated": get_settings().face_threshold_validated,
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
                existing = db.execute(select(Attendance.id, Attendance.status).where(
                    Attendance.student_id == student_id, Attendance.session_id == session_id)).one()
                result["status"] = "already_recorded"
                result["attendance_status"] = existing.status
                result["message"] = "Attendance was already recorded for this student and session."
            else:
                result["attendance_id"] = row.id
                result["attendance_status"] = row.status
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
