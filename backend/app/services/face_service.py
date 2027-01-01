"""Face enrollment orchestration; detection and embedding live in app.ai.pipeline."""
from io import BytesIO
import logging

import cv2
import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from app.ai.pipeline import (EMBEDDING_SIZE as EXPECTED_EMBEDDING_SIZE, MODEL_VERSION,
                             embed_face, get_detector, get_model_version, get_models)
from app.core.config import get_settings
from app.models import FaceEmbedding

logger = logging.getLogger(__name__)


def _fernet() -> Fernet:
    key = get_settings().face_embedding_encryption_key
    if not key:
        raise HTTPException(status_code=503, detail="Face embedding encryption is not configured")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise HTTPException(status_code=503, detail="FACE_EMBEDDING_ENCRYPTION_KEY is invalid") from exc


def encrypt_embedding(vector: np.ndarray) -> bytes:
    """Encrypt little-endian float32 bytes using the separately configured Fernet key."""
    return _fernet().encrypt(np.asarray(vector, dtype="<f4").tobytes())


def decrypt_embedding(ciphertext: bytes) -> np.ndarray:
    """Internal helper for future recognition workflows; never exposed by API routes."""
    try:
        raw = _fernet().decrypt(ciphertext)
    except InvalidToken as exc:
        raise ValueError("Stored face embedding could not be decrypted") from exc
    vector = np.frombuffer(raw, dtype="<f4")
    if vector.shape != (EXPECTED_EMBEDDING_SIZE,) or not np.isfinite(vector).all():
        raise ValueError("Stored face embedding is invalid")
    return vector.copy()


def decode_face_image(image_bytes: bytes) -> np.ndarray:
    """Validate a JPEG/PNG and decode EXIF-corrected BGR pixels."""
    settings = get_settings()
    if not image_bytes:
        raise HTTPException(status_code=422, detail="Image file is empty")
    if len(image_bytes) > settings.max_face_image_bytes:
        raise HTTPException(status_code=413, detail="Face image exceeds the upload size limit")
    try:
        image = Image.open(BytesIO(image_bytes))
        if image.format not in {"JPEG", "PNG"}:
            raise HTTPException(status_code=415, detail="Only JPEG and PNG images are accepted")
        image.verify()
        image = ImageOps.exif_transpose(Image.open(BytesIO(image_bytes))).convert("RGB")
        if image.width > 8000 or image.height > 8000 or image.width * image.height > 25_000_000:
            raise HTTPException(status_code=422, detail="Image dimensions are too large")
        return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, cv2.error) as exc:
        raise HTTPException(status_code=422, detail="Uploaded file is not a valid JPEG or PNG image") from exc


def detect_faces(image_bytes: bytes) -> dict:
    """Run the shared detector and return boxes and landmarks in image pixels."""
    image_bgr = decode_face_image(image_bytes)
    height, width = image_bgr.shape[:2]
    try:
        faces = get_detector().detect(image_bgr)
    except (FileNotFoundError, ImportError, RuntimeError, ValueError, cv2.error) as exc:
        raise HTTPException(status_code=503, detail=f"Face detection is unavailable: {exc}") from exc
    output = []
    for face in faces:
        logger.info("face_detection confidence=%.5f", float(face["confidence"]))
        box = face.get("display_box", face["box"])
        item = {"bbox": [float(value) for value in box],
                "confidence": float(face["confidence"])}
        if face.get("landmarks") is not None:
            item["landmarks"] = np.asarray(face["landmarks"], dtype=np.float32).tolist()
        output.append(item)
    return {"coordinate_space": "image_pixels", "image_width": width,
            "image_height": height, "faces": output}


def create_embedding(image_bytes: bytes) -> tuple[bytes, str]:
    image_bgr = decode_face_image(image_bytes)
    if min(image_bgr.shape[:2]) < 160:
        raise HTTPException(status_code=422, detail="Face image is too small")

    try:
        detector, recognizer = get_models()
        faces = detector.detect(image_bgr)
        for index, face in enumerate(faces, start=1):
            logger.info("face_detection context=enrollment face_index=%d confidence=%.5f",
                        index, float(face.get("confidence", 0.0)))
        if not faces:
            raise HTTPException(status_code=422, detail="No face detected. Center one face in the camera and try again.")
        if len(faces) != 1:
            raise HTTPException(status_code=422, detail="Multiple faces detected. Capture an image with one person only.")
        try:
            vector = embed_face(recognizer, image_bgr, faces[0])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return encrypt_embedding(vector), get_model_version()
    except HTTPException:
        raise
    except (FileNotFoundError, ImportError, RuntimeError, ValueError, cv2.error) as exc:
        raise HTTPException(status_code=503, detail=f"Face recognition service is unavailable: {exc}") from exc


def new_face_embedding(student_id: int, encrypted: bytes, model_version: str, user_id: int) -> FaceEmbedding:
    return FaceEmbedding(student_id=student_id, embedding=encrypted, model_version=model_version,
                         is_active=True, consented_by=user_id)
