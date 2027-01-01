"""Bounding-box face detection using the trained ``best (4).keras`` model."""
from pathlib import Path
import threading

import cv2
import numpy as np
import tensorflow as tf
from app.ai.pipeline import MAX_FACES_PER_FRAME

SIZE, GRID = 320, 10
MODEL_PATH = Path(__file__).resolve().parent / "best (4).keras"
MAX_CANDIDATES_BEFORE_NMS = 500


@tf.keras.utils.register_keras_serializable(
    package="src.models.detection_head", name="ObjectnessBiasInitializer")
class ObjectnessBiasInitializer(tf.keras.initializers.Initializer):
    """Compatibility shim for the custom initializer stored in the checkpoint."""

    def __init__(self, prior=0.01, num_channels=5):
        self.prior, self.num_channels = prior, num_channels

    def __call__(self, shape, dtype=None):
        return tf.zeros(shape, dtype=dtype or tf.float32)

    def get_config(self):
        return {"prior": self.prior, "num_channels": self.num_channels}


def _sigmoid(values):
    values = np.clip(values, -60.0, 60.0)
    return 1.0 / (1.0 + np.exp(-values))


def _iou(first, second):
    x1, y1 = max(first[0], second[0]), max(first[1], second[1])
    x2, y2 = min(first[2], second[2]), min(first[3], second[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = ((first[2] - first[0]) * (first[3] - first[1]) +
             (second[2] - second[0]) * (second[3] - second[1]) - intersection)
    return intersection / union if union > 0 else 0.0


class FaceDetector:
    """Load the Keras detector once and return up to four source-pixel boxes."""

    def __init__(self, model_path=MODEL_PATH, conf_threshold=0.5,
                 nms_iou=0.4, max_faces=MAX_FACES_PER_FRAME):
        path = Path(model_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Face detection model not found: {path}")
        self.model = tf.keras.models.load_model(
            str(path), compile=False,
            custom_objects={"ObjectnessBiasInitializer": ObjectnessBiasInitializer})
        self.conf_threshold = float(conf_threshold)
        self.nms_iou = float(nms_iou)
        self.max_faces = max(1, int(max_faces))
        self._lock = threading.Lock()

    @staticmethod
    def preprocess(image_bgr):
        rgb = cv2.cvtColor(cv2.resize(image_bgr, (SIZE, SIZE)), cv2.COLOR_BGR2RGB)
        return (rgb.astype(np.float32) / 255.0)[None, ...]

    def detect(self, image_bgr):
        """Detect across overlapping square views and return image-pixel boxes."""
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("Invalid image")
        height, width = image_bgr.shape[:2]
        found = self._detect_views(image_bgr)

        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        low, median, high = np.percentile(gray, (10, 50, 90))
        clipped_highlights = float(np.mean(gray >= 250))
        if median < 75 or high - low < 48 or clipped_highlights > 0.18:
            found.extend(self._detect_views(self._enhance_luminance(image_bgr)))

        if len(found) > MAX_CANDIDATES_BEFORE_NMS:
            found = sorted(found, key=lambda face: face["confidence"], reverse=True)[:MAX_CANDIDATES_BEFORE_NMS]
        merged = self._nms(found)
        for face in merged:
            face["display_box"] = self._expand_box(face["box"], width, height, padding=0.12)
        return merged

    def _detect_views(self, image_bgr):
        height, width = image_bgr.shape[:2]
        tile_side = min(height, width)
        if tile_side > 0 and max(height, width) / tile_side >= 1.05:
            found = []
            if width > height:
                for left in self._tile_positions(width, tile_side):
                    found.extend(self._translate(self._detect_one(image_bgr[:, left:left + tile_side]), left, 0))
            else:
                for top in self._tile_positions(height, tile_side):
                    found.extend(self._translate(self._detect_one(image_bgr[top:top + tile_side, :]), 0, top))
            return found
        return self._detect_one(image_bgr)

    def _detect_one(self, image_bgr):
        height, width = image_bgr.shape[:2]
        with self._lock:
            prediction = self.model(self.preprocess(image_bgr), training=False).numpy()[0]
        if prediction.shape != (GRID, GRID, 5):
            raise ValueError(f"Unsupported Keras detector output shape: {prediction.shape}")
        values = _sigmoid(prediction)
        found = []
        for row, column in zip(*np.where(values[..., 0] >= self.conf_threshold)):
            confidence, tx, ty, box_width, box_height = values[row, column]
            center_x, center_y = (column + tx) / GRID * width, (row + ty) / GRID * height
            pixel_width, pixel_height = box_width * width, box_height * height
            box = [float(max(0, center_x - pixel_width / 2)),
                   float(max(0, center_y - pixel_height / 2)),
                   float(min(width, center_x + pixel_width / 2)),
                   float(min(height, center_y + pixel_height / 2))]
            if box[2] > box[0] and box[3] > box[1]:
                found.append({"box": box, "confidence": float(confidence)})
        return found

    @staticmethod
    def _enhance_luminance(image_bgr):
        lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
        lightness, channel_a, channel_b = cv2.split(lab)
        equalizer = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = cv2.merge((equalizer.apply(lightness), channel_a, channel_b))
        return cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)

    @staticmethod
    def _expand_box(box, image_width, image_height, padding=0.12):
        x1, y1, x2, y2 = box
        margin_x, margin_y = (x2 - x1) * padding, (y2 - y1) * padding
        return [float(max(0, x1 - margin_x)), float(max(0, y1 - margin_y)),
                float(min(image_width, x2 + margin_x)), float(min(image_height, y2 + margin_y))]

    @staticmethod
    def _tile_positions(length, tile_side, overlap=0.35):
        if length <= tile_side:
            return [0]
        last = length - tile_side
        max_step = max(1, int(tile_side * (1.0 - overlap)))
        segments = max(1, (last + max_step - 1) // max_step)
        return [int(round(index * last / segments)) for index in range(segments + 1)]

    @staticmethod
    def _translate(faces, offset_x, offset_y):
        return [{"box": [face["box"][0] + offset_x, face["box"][1] + offset_y,
                         face["box"][2] + offset_x, face["box"][3] + offset_y],
                 "confidence": face["confidence"]} for face in faces]

    def _nms(self, found):
        """Confidence-weight merge overlapping predictions from adjacent views."""
        remaining = sorted(found, key=lambda face: face["confidence"], reverse=True)
        kept = []
        while remaining:
            seed = remaining.pop(0)
            cluster, leftovers = [seed], []
            for face in remaining:
                (cluster if _iou(seed["box"], face["box"]) >= self.nms_iou else leftovers).append(face)
            remaining = leftovers
            weights = np.asarray([face["confidence"] for face in cluster], dtype=np.float64)
            boxes = np.asarray([face["box"] for face in cluster], dtype=np.float64)
            box = np.average(boxes, axis=0, weights=weights).astype(float).tolist()
            kept.append({"box": box, "confidence": float(max(face["confidence"] for face in cluster))})
        return kept[:self.max_faces]

    @staticmethod
    def crop(image_bgr, box, margin=0.2):
        from app.ai.pipeline import crop_face_square
        return crop_face_square(image_bgr, box, margin)


__all__ = ["FaceDetector", "MODEL_PATH"]
