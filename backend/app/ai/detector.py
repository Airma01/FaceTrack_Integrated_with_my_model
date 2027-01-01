"""Ensemble face boxes from the Keras grid detector and SCRFD-style ONNX model."""
from pathlib import Path
import threading

import cv2
import numpy as np
import tensorflow as tf

SIZE, GRID = 320, 10
MODEL_PATH = Path(__file__).resolve().parent / "best (4).keras"
ONNX_MODEL_PATH = Path(__file__).resolve().parent / "face_det.onnx"
ONNX_SIZE = 640
ONNX_STRIDES = (8, 16, 32)


@tf.keras.utils.register_keras_serializable(
    package="src.models.detection_head", name="ObjectnessBiasInitializer")
class ObjectnessBiasInitializer(tf.keras.initializers.Initializer):
    """Compatibility shim for the custom initializer saved with the checkpoint."""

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
    """Load both detectors once and return fused boxes in source-image pixels."""

    def __init__(self, model_path=MODEL_PATH, onnx_model_path=ONNX_MODEL_PATH,
                 conf_threshold=0.5, nms_iou=0.4):
        path = Path(model_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Face detection model not found: {path}")
        self.model = tf.keras.models.load_model(
            str(path), compile=False,
            custom_objects={"ObjectnessBiasInitializer": ObjectnessBiasInitializer})
        onnx_path = Path(onnx_model_path).expanduser().resolve()
        self.onnx_net = None
        self.onnx_output_names = ()
        if onnx_path.is_file():
            try:
                self.onnx_net = cv2.dnn.readNetFromONNX(str(onnx_path))
                self.onnx_output_names = tuple(self.onnx_net.getUnconnectedOutLayersNames())
            except cv2.error as exc:
                raise RuntimeError(f"Face detection ONNX model could not be loaded: {onnx_path}") from exc
        self.conf_threshold = float(conf_threshold)
        self.nms_iou = float(nms_iou)
        self._lock = threading.Lock()

    @staticmethod
    def preprocess(image_bgr):
        rgb = cv2.cvtColor(cv2.resize(image_bgr, (SIZE, SIZE)), cv2.COLOR_BGR2RGB)
        return (rgb.astype(np.float32) / 255.0)[None, ...]

    def detect(self, image_bgr):
        """Detect with a square view or overlapping square tiles; return source-pixel boxes."""
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("Invalid image")
        height, width = image_bgr.shape[:2]
        found = self._detect_views(image_bgr)

        # Keep the trained model's normal input unchanged for ordinary frames.
        # A second luminance-equalized pass helps only when the source is dim,
        # nearly flat in contrast, or heavily clipped by bright light.
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        low, median, high = np.percentile(gray, (10, 50, 90))
        clipped_highlights = float(np.mean(gray >= 250))
        if median < 75 or high - low < 48 or clipped_highlights > 0.18:
            enhanced = self._enhance_luminance(image_bgr)
            found.extend(self._detect_views(enhanced))

        merged = self._nms(found)
        for face in merged:
            face["display_box"] = self._expand_box(face["box"], width, height, padding=0.12)
        return merged

    def _detect_views(self, image_bgr):
        height, width = image_bgr.shape[:2]
        # The model has a 10x10 output grid. Square overlapping views preserve
        # face detail when a face occupies only a small part of a wide/tall frame.
        tile_side = min(height, width)
        # Even modest aspect-ratio differences are handled as square views so
        # the detector never stretches faces to fit its 320x320 input.
        if tile_side > 0 and max(height, width) / tile_side >= 1.05:
            found = []
            if width > height:
                for left in self._tile_positions(width, tile_side):
                    tile = image_bgr[:, left:left + tile_side]
                    found.extend(self._translate(self._detect_one(tile), left, 0))
            else:
                for top in self._tile_positions(height, tile_side):
                    tile = image_bgr[top:top + tile_side, :]
                    found.extend(self._translate(self._detect_one(tile), 0, top))
        else:
            found = self._detect_one(image_bgr)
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
        margin_x = (x2 - x1) * padding
        margin_y = (y2 - y1) * padding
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
        translated = []
        for face in faces:
            x1, y1, x2, y2 = face["box"]
            translated.append({"box": [x1 + offset_x, y1 + offset_y,
                                        x2 + offset_x, y2 + offset_y],
                               "confidence": face["confidence"]})
        return translated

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
        if getattr(self, "onnx_net", None) is not None:
            found.extend(self._detect_onnx(image_bgr))
        return found

    def _detect_onnx(self, image_bgr):
        """Decode the SCRFD-style cls/obj/bbox feature levels from face_det.onnx."""
        height, width = image_bgr.shape[:2]
        resized = cv2.resize(image_bgr, (ONNX_SIZE, ONNX_SIZE), interpolation=cv2.INTER_LINEAR)
        blob = cv2.dnn.blobFromImage(
            resized, scalefactor=1.0 / 128.0, size=(ONNX_SIZE, ONNX_SIZE),
            mean=(127.5, 127.5, 127.5), swapRB=True, crop=False)
        with self._lock:
            self.onnx_net.setInput(blob)
            predictions = self.onnx_net.forward(list(self.onnx_output_names))
        outputs = dict(zip(self.onnx_output_names, predictions))
        found = []
        scale_x, scale_y = width / ONNX_SIZE, height / ONNX_SIZE
        for stride in ONNX_STRIDES:
            cls_name, obj_name, bbox_name = f"cls_{stride}", f"obj_{stride}", f"bbox_{stride}"
            if any(name not in outputs for name in (cls_name, obj_name, bbox_name)):
                raise ValueError(f"ONNX detector is missing stride-{stride} outputs")
            class_scores = np.asarray(outputs[cls_name], dtype=np.float32).reshape(-1)
            object_scores = np.asarray(outputs[obj_name], dtype=np.float32).reshape(-1)
            distances = np.asarray(outputs[bbox_name], dtype=np.float32).reshape(-1, 4)
            if not (len(class_scores) == len(object_scores) == len(distances)):
                raise ValueError(f"ONNX detector output size mismatch at stride {stride}")
            grid_height = ONNX_SIZE // stride
            grid_width = ONNX_SIZE // stride
            if len(distances) != grid_height * grid_width:
                raise ValueError(f"Unsupported ONNX anchor layout at stride {stride}")
            scores = class_scores * object_scores
            for index in np.flatnonzero(scores >= self.conf_threshold):
                row, column = divmod(int(index), grid_width)
                center_x = (column + 0.5) * stride
                center_y = (row + 0.5) * stride
                left, top, right, bottom = distances[index] * stride
                x1 = max(0.0, (center_x - left) * scale_x)
                y1 = max(0.0, (center_y - top) * scale_y)
                x2 = min(float(width), (center_x + right) * scale_x)
                y2 = min(float(height), (center_y + bottom) * scale_y)
                if x2 > x1 and y2 > y1:
                    found.append({"box": [float(x1), float(y1), float(x2), float(y2)],
                                  "confidence": float(scores[index])})
        return found

    def _nms(self, found):
        """Merge overlapping tile predictions instead of keeping a loose first box."""
        remaining = sorted(found, key=lambda face: face["confidence"], reverse=True)
        kept = []
        while remaining:
            seed = remaining.pop(0)
            cluster = [seed]
            leftovers = []
            for face in remaining:
                if _iou(seed["box"], face["box"]) >= self.nms_iou:
                    cluster.append(face)
                else:
                    leftovers.append(face)
            remaining = leftovers

            weights = np.asarray([face["confidence"] for face in cluster], dtype=np.float64)
            boxes = np.asarray([face["box"] for face in cluster], dtype=np.float64)
            merged_box = np.average(boxes, axis=0, weights=weights).tolist()
            kept.append({"box": [float(value) for value in merged_box],
                         "confidence": float(max(face["confidence"] for face in cluster))})
        return kept

    @staticmethod
    def crop(image_bgr, box, margin=0.2):
        from app.ai.pipeline import crop_face_square
        return crop_face_square(image_bgr, box, margin)


__all__ = ["FaceDetector", "MODEL_PATH", "ONNX_MODEL_PATH"]
