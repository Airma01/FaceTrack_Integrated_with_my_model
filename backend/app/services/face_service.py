"""Face enrollment orchestration; trained detector and recognizer remain independent."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings
from app.models import FaceEmbedding

AI_DIR = Path(__file__).resolve().parents[1] / "ai"
YUNET_PATH = AI_DIR / "models" / "face_detection_yunet_2023mar.onnx"
# Version the preprocessing contract too: legacy non-flipped embeddings must not
# be mixed with Umeyama-aligned, flip-averaged v2 embeddings.
MODEL_VERSION = "best_model.pt+yunet-2023mar+umeyama-flip-v2"
EXPECTED_EMBEDDING_SIZE = 512


@lru_cache(maxsize=1)
def _models():
    from app.ai.detector import FaceDetector
    from app.ai.recognizer import FaceRecognizer
    import torch

    detector = FaceDetector(str(AI_DIR / "best (4).keras"))
    device = "cuda" if torch.cuda.is_available() else "cpu"
    recognizer = FaceRecognizer(str(AI_DIR / "best_model.pt"), device=device)
    if not YUNET_PATH.is_file():
        raise FileNotFoundError(f"YuNet landmark model not found: {YUNET_PATH}")
    if not hasattr(cv2, "FaceDetectorYN_create"):
        raise RuntimeError("Installed OpenCV does not provide FaceDetectorYN; install opencv-python >= 4.7")
    return detector, recognizer


def _landmarks(image_bgr):
    h, w = image_bgr.shape[:2]
    yunet = cv2.FaceDetectorYN_create(str(YUNET_PATH), "", (w, h), 0.55, 0.3, 5000)
    _retval, faces = yunet.detect(image_bgr)
    if faces is None:
        return []
    results = []
    for row in faces:
        x, y, bw, bh = [float(v) for v in row[:4]]
        points = yunet_to_arcface_landmarks(np.asarray(row[4:14], dtype=np.float32).reshape(5, 2))
        results.append({"box": [x, y, x + bw, y + bh], "landmarks": points})
    return results


def yunet_to_arcface_landmarks(points: np.ndarray) -> np.ndarray:
    """Convert YuNet's RE, LE, nose, RM, LM order to the recognizer's LE, RE, nose, LM, RM order."""
    points = np.asarray(points, dtype=np.float32)
    if points.shape != (5, 2):
        raise ValueError("YuNet landmarks must have shape (5, 2)")
    return points[[1, 0, 2, 4, 3]]


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    overlap = max(0, x2 - x1) * max(0, y2 - y1)
    union = max(0, a[2] - a[0]) * max(0, a[3] - a[1]) + max(0, b[2] - b[0]) * max(0, b[3] - b[1]) - overlap
    return overlap / union if union > 0 else 0.0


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


def create_embedding(image_bytes: bytes) -> tuple[bytes, str]:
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
        image_bgr = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, cv2.error) as exc:
        raise HTTPException(status_code=422, detail="Uploaded file is not a valid JPEG or PNG image") from exc
    if min(image_bgr.shape[:2]) < 160:
        raise HTTPException(status_code=422, detail="Face image is too small")

    try:
        detector, recognizer = _models()
        faces = detector.detect(image_bgr)
        if not faces:
            raise HTTPException(status_code=422, detail="No face detected. Center one face in the camera and try again.")
        if len(faces) != 1:
            raise HTTPException(status_code=422, detail="Multiple faces detected. Capture an image with one person only.")
        x1, y1, x2, y2 = faces[0]["box"]
        if (x2 - x1) < 96 or (y2 - y1) < 96:
            raise HTTPException(status_code=422, detail="Face image is too small; move closer to the camera.")
        landmarks_list = _landmarks(image_bgr)
        if not landmarks_list:
            raise HTTPException(status_code=422, detail="Face landmarks could not be detected. Improve lighting and try again.")
        if len(landmarks_list) != 1:
            raise HTTPException(status_code=422, detail="Multiple faces detected. Capture an image with one person only.")
        aligned_matches = [(_iou(faces[0]["box"], candidate["box"]), candidate) for candidate in landmarks_list]
        overlap, matched = max(aligned_matches, key=lambda pair: pair[0])
        if overlap < 0.2:
            raise HTTPException(status_code=422, detail="Face alignment failed. Center one face and try again.")
        landmarks = matched["landmarks"]
        if not np.isfinite(landmarks).all():
            raise HTTPException(status_code=422, detail="Face landmarks are invalid; try another image.")
        aligned = recognizer.align(image_bgr, landmarks)
        if aligned is None or aligned.size == 0:
            raise HTTPException(status_code=422, detail="Face alignment failed; try another image.")
        blur_score = float(cv2.Laplacian(aligned, cv2.CV_64F).var())
        if blur_score < 25:
            raise HTTPException(status_code=422, detail="Image quality is insufficient; hold still in better lighting.")
        vector = np.asarray(recognizer.embed(aligned), dtype=np.float32).reshape(-1)
        if vector.shape != (EXPECTED_EMBEDDING_SIZE,) or not np.isfinite(vector).all():
            raise HTTPException(status_code=422, detail="Recognizer returned an invalid face embedding")
        norm = float(np.linalg.norm(vector))
        if not np.isfinite(norm) or norm < 1e-8:
            raise HTTPException(status_code=422, detail="Recognizer returned an empty face embedding")
        vector = vector / norm
        return encrypt_embedding(vector), MODEL_VERSION
    except HTTPException:
        raise
    except (FileNotFoundError, ImportError, RuntimeError, ValueError, cv2.error) as exc:
        raise HTTPException(status_code=503, detail=f"Face recognition service is unavailable: {exc}") from exc


def new_face_embedding(student_id: int, encrypted: bytes, model_version: str, user_id: int) -> FaceEmbedding:
    return FaceEmbedding(student_id=student_id, embedding=encrypted, model_version=model_version,
                         is_active=True, consented_by=user_id)
