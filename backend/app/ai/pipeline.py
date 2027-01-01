"""The shared face-detect -> align/crop -> embed path for enrollment and attendance."""
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

AI_DIR = Path(__file__).resolve().parent
YUNET_DETECTOR_PATH = AI_DIR / "models" / "face_detection.onnx"
LEGACY_DETECTOR_PATH = AI_DIR / "best (4).keras"
DETECTOR_PATH = YUNET_DETECTOR_PATH  # Stable path alias for the active detector.
RECOGNIZER_PATH = AI_DIR / "best_model.pt"
# Bump whenever detection, alignment or preprocessing changes: embeddings made by
# different pipelines must never be compared.
MODEL_VERSION = "yunet-2023mar+best_model-mbf+five-point-aligned-rgb112-flip-v9"
LEGACY_MODEL_VERSION = "best4-keras+best_model-mbf+square-crop-flip-lighting-v8"
EMBEDDING_SIZE = 512
MAX_FACES_PER_FRAME = 4
MIN_SHARPNESS = 25.0


def get_model_version():
    """Return the exact preprocessing version selected for this server process."""
    from app.core.config import get_settings

    return LEGACY_MODEL_VERSION if get_settings().face_detector_backend == "keras" else MODEL_VERSION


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
    """Load/cache the configured detector once for enrollment and attendance."""
    from app.core.config import get_settings

    settings = get_settings()
    if settings.face_detector_backend == "keras":
        from app.ai.keras_detector_legacy import FaceDetector

        return FaceDetector(model_path=LEGACY_DETECTOR_PATH,
                            conf_threshold=settings.face_detection_threshold)

    from app.ai.detector import FaceDetector

    return FaceDetector(model_path=YUNET_DETECTOR_PATH,
                        conf_threshold=settings.face_detection_threshold,
                        nms_threshold=settings.face_detection_nms_threshold,
                        max_faces=MAX_FACES_PER_FRAME,
                        max_processing_side=settings.face_detection_max_side)


@lru_cache(maxsize=1)
def get_models():
    """Load the configured detector and existing MobileFaceNet recognizer once."""
    import torch

    from app.ai.recognizer import FaceRecognizer

    detector = get_detector()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    return detector, FaceRecognizer(str(RECOGNIZER_PATH), device=device)


def _face_crop(image_bgr, face):
    """Quality-check then align with YuNet landmarks (legacy fallback: square crop)."""
    try:
        box = np.asarray(face.get("box"), dtype=np.float32)
    except (TypeError, ValueError) as exc:
        raise ValueError("Face detector returned an invalid bounding box.") from exc
    if box.shape != (4,) or not np.isfinite(box).all():
        raise ValueError("Face detector returned an invalid bounding box.")
    x1, y1, x2, y2 = (float(value) for value in box)
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Face detector returned an invalid bounding box.")
    from app.core.config import get_settings

    if min(x2 - x1, y2 - y1) < get_settings().face_min_size:
        raise ValueError("Face is too small; move closer to the camera.")
    quality_crop = crop_face_square(image_bgr, face["box"])
    if quality_crop is None or quality_crop.size == 0:
        raise ValueError("Face alignment is outside the camera image; center your face and try again.")
    if float(cv2.Laplacian(quality_crop, cv2.CV_64F).var()) < MIN_SHARPNESS:
        raise ValueError("Image quality is insufficient; improve lighting and hold still.")

    landmarks = face.get("landmarks")
    if landmarks is None:
        # This path is only used by the opt-in Keras rollback detector. Its
        # embedding version remains distinct from the YuNet aligned pipeline.
        return quality_crop
    try:
        landmarks = np.asarray(landmarks, dtype=np.float32)
    except (TypeError, ValueError) as exc:
        raise ValueError("Face landmarks are invalid; face alignment was skipped.") from exc
    height, width = image_bgr.shape[:2]
    if (landmarks.shape != (5, 2) or not np.isfinite(landmarks).all() or
            (landmarks[:, 0] < 0).any() or (landmarks[:, 0] >= width).any() or
            (landmarks[:, 1] < 0).any() or (landmarks[:, 1] >= height).any() or
            float(np.ptp(landmarks[:, 0])) < 2 or float(np.ptp(landmarks[:, 1])) < 2):
        raise ValueError("Face landmarks are invalid; face alignment was skipped.")
    from app.ai.recognizer import FaceRecognizer

    aligned = FaceRecognizer.align(image_bgr, landmarks)
    if aligned is None or aligned.shape != (112, 112, 3):
        raise ValueError("Face alignment failed; center your face and try again.")

    return aligned


def _normalise_vector(vector):
    vector = np.asarray(vector, np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    if vector.shape != (EMBEDDING_SIZE,) or not np.isfinite(vector).all() or norm < 1e-8:
        raise ValueError("Recognizer returned an invalid face embedding.")
    return vector / norm


def embed_faces(recognizer, image_bgr, faces):
    """Validate crops and batch-embed multiple faces; return (vector, error) pairs."""
    results = [(None, None) for _ in faces]
    prepared = []
    for index, face in enumerate(faces):
        try:
            prepared.append((index, _face_crop(image_bgr, face)))
        except ValueError as exc:
            results[index] = (None, str(exc))
    if not prepared:
        return results

    crops = [crop for _, crop in prepared]
    batch_embed = getattr(recognizer, "embed_batch", None)
    vectors = batch_embed(crops) if batch_embed else [recognizer.embed(crop) for crop in crops]
    vectors = np.asarray(vectors, dtype=np.float32)
    if vectors.shape != (len(prepared), EMBEDDING_SIZE):
        raise ValueError("Recognizer returned an invalid batch of face embeddings.")
    for (index, _), vector in zip(prepared, vectors):
        try:
            results[index] = (_normalise_vector(vector), None)
        except ValueError as exc:
            results[index] = (None, str(exc))
    return results


def embed_face(recognizer, image_bgr, face):
    """Square-crop and embed one face using the shared enrollment/live path."""
    vector, error = embed_faces(recognizer, image_bgr, [face])[0]
    if error:
        raise ValueError(error)
    return vector
