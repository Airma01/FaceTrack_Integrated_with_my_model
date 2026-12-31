"""Face detection with best (4).keras: 320x320 input -> 10x10 grid of (conf, x, y, w, h)."""
from pathlib import Path
import threading

import cv2
import numpy as np
import tensorflow as tf

SIZE, GRID = 320, 10


@tf.keras.utils.register_keras_serializable(
    package="src.models.detection_head", name="ObjectnessBiasInitializer")
class ObjectnessBiasInitializer(tf.keras.initializers.Initializer):
    """Stand-in for the training-time class the saved model refers to (weights overwrite it)."""

    def __init__(self, prior=0.01, num_channels=5):
        self.prior, self.num_channels = prior, num_channels

    def __call__(self, shape, dtype=None):
        return tf.zeros(shape, dtype=dtype or tf.float32)

    def get_config(self):
        return {"prior": self.prior, "num_channels": self.num_channels}


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


class FaceDetector:
    def __init__(self, model_path="best (4).keras", conf_threshold=0.5, nms_iou=0.4):
        if not Path(model_path).is_file():
            raise FileNotFoundError(f"Detection model not found: {model_path}")
        self.model = tf.keras.models.load_model(
            model_path, compile=False,
            custom_objects={"ObjectnessBiasInitializer": ObjectnessBiasInitializer})
        self.conf_threshold = conf_threshold
        self.nms_iou = nms_iou
        self._lock = threading.Lock()

    def preprocess(self, image_bgr):
        rgb = cv2.cvtColor(cv2.resize(image_bgr, (SIZE, SIZE)), cv2.COLOR_BGR2RGB)
        return (rgb.astype(np.float32) / 255.0)[None]

    def detect(self, image_bgr):
        """BGR uint8 image -> [{'box': [x1, y1, x2, y2], 'confidence': float}]."""
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("Invalid image")
        height, width = image_bgr.shape[:2]
        with self._lock:
            out = self.model(self.preprocess(image_bgr), training=False).numpy()[0]
        out = _sigmoid(out)
        found = []
        for row, col in zip(*np.where(out[..., 0] >= self.conf_threshold)):
            conf, tx, ty, w, h = out[row, col]
            cx, cy = (col + tx) / GRID * width, (row + ty) / GRID * height
            bw, bh = w * width, h * height
            box = [float(max(0, cx - bw / 2)), float(max(0, cy - bh / 2)),
                   float(min(width, cx + bw / 2)), float(min(height, cy + bh / 2))]
            found.append({"box": box, "confidence": float(conf)})
        found.sort(key=lambda d: d["confidence"], reverse=True)
        kept = []
        for d in found:
            if all(_iou(d["box"], k["box"]) < self.nms_iou for k in kept):
                kept.append(d)
        return kept

    @staticmethod
    def crop(image_bgr, box, margin=0.0):
        x1, y1, x2, y2 = box
        mx, my = (x2 - x1) * margin, (y2 - y1) * margin
        h, w = image_bgr.shape[:2]
        return image_bgr[max(0, int(y1 - my)):min(h, int(y2 + my)),
                         max(0, int(x1 - mx)):min(w, int(x2 + mx))]