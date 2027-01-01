"""OpenCV YuNet face detection with source-pixel boxes and five landmarks."""
from pathlib import Path
import threading

import cv2
import numpy as np

from app.ai.pipeline import MAX_FACES_PER_FRAME


MODEL_PATH = Path(__file__).resolve().parent / "models" / "face_detection.onnx"
MAX_PROCESSING_SIDE = 960
MAX_CANDIDATES = 500


class FaceDetector:
    """Load YuNet once and return at most four detected faces per frame.

    Landmarks use YuNet's native order: subject-right eye, subject-left eye,
    nose tip, subject-right mouth corner, subject-left mouth corner. This
    matches the image-left-to-right order expected by the ArcFace template.
    """

    def __init__(self, model_path=MODEL_PATH, conf_threshold=0.5,
                 nms_threshold=0.3, max_faces=MAX_FACES_PER_FRAME,
                 max_processing_side=MAX_PROCESSING_SIDE):
        path = Path(model_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"model not found: {path}")
        if not hasattr(cv2, "FaceDetectorYN") and not hasattr(cv2, "FaceDetectorYN_create"):
            raise RuntimeError("OpenCV FaceDetectorYN is unavailable; install opencv-python 4.7 or newer")

        create = getattr(cv2, "FaceDetectorYN_create", None)
        if create is None:
            create = cv2.FaceDetectorYN.create
        try:
            self.model = create(
                str(path), "", (320, 320), float(conf_threshold), float(nms_threshold),
                int(MAX_CANDIDATES), cv2.dnn.DNN_BACKEND_OPENCV, cv2.dnn.DNN_TARGET_CPU,
            )
        except cv2.error as exc:
            raise ValueError(f"YuNet ONNX model could not be loaded by this OpenCV build: {exc}") from exc
        self.conf_threshold = float(conf_threshold)
        self.nms_threshold = float(nms_threshold)
        self.max_faces = min(MAX_FACES_PER_FRAME, max(1, int(max_faces)))
        self.max_processing_side = max(320, int(max_processing_side))
        self._lock = threading.Lock()

    def detect(self, image_bgr):
        """Detect faces, mapping all boxes and landmarks back to original pixels."""
        if image_bgr is None or image_bgr.size == 0 or image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
            raise ValueError("Expected a non-empty three-channel BGR image")
        height, width = image_bgr.shape[:2]
        if height < 1 or width < 1:
            raise ValueError("Invalid image dimensions")

        scale = min(1.0, self.max_processing_side / max(width, height))
        if scale < 1.0:
            processing_width = max(1, int(round(width * scale)))
            processing_height = max(1, int(round(height * scale)))
            processing_image = cv2.resize(image_bgr, (processing_width, processing_height),
                                          interpolation=cv2.INTER_AREA)
        else:
            processing_image = image_bgr
            processing_width, processing_height = width, height
        scale_x, scale_y = width / processing_width, height / processing_height

        try:
            with self._lock:
                self.model.setInputSize((processing_width, processing_height))
                _status, detections = self.model.detect(processing_image)
        except cv2.error as exc:
            raise ValueError(f"YuNet could not process this frame: {exc}") from exc

        if detections is None or len(detections) == 0:
            return []
        rows = sorted(np.asarray(detections), key=lambda row: float(row[14]), reverse=True)
        faces = []
        for row in rows:
            if row.shape[0] < 15:
                continue
            x, y, box_width, box_height = (float(value) for value in row[:4])
            x1 = float(np.clip(x * scale_x, 0, width))
            y1 = float(np.clip(y * scale_y, 0, height))
            x2 = float(np.clip((x + box_width) * scale_x, 0, width))
            y2 = float(np.clip((y + box_height) * scale_y, 0, height))
            if x2 <= x1 or y2 <= y1:
                continue
            landmarks = np.asarray(row[4:14], dtype=np.float32).reshape(5, 2)
            landmarks[:, 0] = np.clip(landmarks[:, 0] * scale_x, 0, width)
            landmarks[:, 1] = np.clip(landmarks[:, 1] * scale_y, 0, height)
            box = [x1, y1, x2, y2]
            faces.append({"box": box, "display_box": self._expand_box(box, width, height),
                          "landmarks": landmarks, "confidence": float(row[14])})
            if len(faces) >= self.max_faces:
                break
        return faces

    @staticmethod
    def _expand_box(box, image_width, image_height, padding=0.12):
        x1, y1, x2, y2 = box
        margin_x, margin_y = (x2 - x1) * padding, (y2 - y1) * padding
        return [float(max(0, x1 - margin_x)), float(max(0, y1 - margin_y)),
                float(min(image_width, x2 + margin_x)), float(min(image_height, y2 + margin_y))]


__all__ = ["FaceDetector", "MODEL_PATH", "MAX_FACES_PER_FRAME"]
