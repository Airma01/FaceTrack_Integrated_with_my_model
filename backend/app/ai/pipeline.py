"""The shared Keras + SCRFD detect -> crop -> embed path for enrollment and attendance."""
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

AI_DIR = Path(__file__).resolve().parent
DETECTOR_PATH = AI_DIR / "best (4).keras"
RECOGNIZER_PATH = AI_DIR / "best_model.pt"
# Bump whenever detection, alignment or preprocessing changes: embeddings made by
# different pipelines must never be compared.
MODEL_VERSION = "best4-keras+face-det-scrfd-onnx+best_model-mbf+square-crop-flip-lighting-v6"
EMBEDDING_SIZE = 512
MIN_SHARPNESS = 25.0


def crop_face_square(image_bgr, box, margin=0.2):
    """Return a padded square crop around a detected face box."""
    x1, y1, x2, y2 = (float(value) for value in box)
    side = max(x2 - x1, y2 - y1) * (1.0 + 2.0 * margin)
    if side < 1:
        return np.empty((0, 0, 3), dtype=image_bgr.dtype)
    side = int(round(side))
    center_x, center_y = (x1 + x2) / 2, (y1 + y2) / 2
    left, top = int(round(center_x - side / 2)), int(round(center_y - side / 2))
    right, bottom = left + side, top + side
    height, width = image_bgr.shape[:2]
    crop = np.zeros((side, side, 3), dtype=image_bgr.dtype)
    source_left, source_top = max(0, left), max(0, top)
    source_right, source_bottom = min(width, right), min(height, bottom)
    if source_right <= source_left or source_bottom <= source_top:
        return np.empty((0, 0, 3), dtype=image_bgr.dtype)
    dest_left, dest_top = source_left - left, source_top - top
    crop[dest_top:dest_top + source_bottom - source_top,
         dest_left:dest_left + source_right - source_left] = image_bgr[source_top:source_bottom,
                                                                       source_left:source_right]
    return crop


@lru_cache(maxsize=1)
def get_detector():
    """Load/cache the detector ensemble once for preview, enrollment, and attendance."""
    from app.core.config import get_settings
    from app.ai.detector import FaceDetector

    settings = get_settings()
    return FaceDetector(model_path=DETECTOR_PATH, conf_threshold=settings.face_detection_threshold)


@lru_cache(maxsize=1)
def get_models():
    """Load the shared detector ensemble and MobileFaceNet recognizer once."""
    import torch

    from app.ai.recognizer import FaceRecognizer

    detector = get_detector()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    return detector, FaceRecognizer(str(RECOGNIZER_PATH), device=device)


def embed_face(recognizer, image_bgr, face):
    """Square-crop one Keras box and embed it. Enrollment and attendance share this path."""
    x1, y1, x2, y2 = face["box"]
    from app.core.config import get_settings

    if min(x2 - x1, y2 - y1) < get_settings().face_min_size:
        raise ValueError("Face is too small; move closer to the camera.")
    cropped = crop_face_square(image_bgr, face["box"])
    if cropped is None or cropped.size == 0:
        raise ValueError("Face crop is outside the camera image; center your face and try again.")
    if float(cv2.Laplacian(cropped, cv2.CV_64F).var()) < MIN_SHARPNESS:
        raise ValueError("Image quality is insufficient; improve lighting and hold still.")
    vector = np.asarray(recognizer.embed(cropped), np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    if vector.shape != (EMBEDDING_SIZE,) or not np.isfinite(vector).all() or norm < 1e-8:
        raise ValueError("Recognizer returned an invalid face embedding.")
    return vector / norm
