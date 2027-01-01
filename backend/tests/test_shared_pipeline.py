"""Tests against the real model files. Photo tests need FACE_TEST_IMAGE (one clear face)."""
from io import BytesIO
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import cv2
from cryptography.fernet import Fernet
import numpy as np
from PIL import Image

from app.ai import pipeline
from app.core.config import get_settings
from app.services.attendance_recognition_service import _decode_frame, _match_face
from app.services.face_service import create_embedding, decrypt_embedding

IMAGE = os.environ.get("FACE_TEST_IMAGE")


class ModelPathTests(unittest.TestCase):
    def test_paths_are_absolute_and_models_load_from_any_directory(self):
        self.assertTrue(pipeline.DETECTOR_PATH.is_absolute() and pipeline.RECOGNIZER_PATH.is_absolute())
        previous = Path.cwd()
        try:
            os.chdir(previous.anchor)
            pipeline.get_models.cache_clear()
            detector, recognizer = pipeline.get_models()
        finally:
            os.chdir(previous)
        self.assertEqual(detector.detect(np.zeros((480, 640, 3), np.uint8)), [])
        vector = recognizer.embed(np.full((112, 112, 3), 90, np.uint8))
        self.assertEqual(vector.shape, (512,))
        self.assertAlmostEqual(float(np.linalg.norm(vector)), 1.0, places=5)


@unittest.skipUnless(IMAGE, "set FACE_TEST_IMAGE to a photo containing one face")
class RealFaceTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"FACE_EMBEDDING_ENCRYPTION_KEY": Fernet.generate_key().decode()})
        self.env.start()
        get_settings.cache_clear()
        buffer = BytesIO()
        Image.open(IMAGE).convert("RGB").save(buffer, "JPEG", quality=95)
        self.content = buffer.getvalue()

    def tearDown(self):
        self.env.stop()
        get_settings.cache_clear()

    def test_keras_detector_boxes_produce_square_crops(self):
        image = _decode_frame(self.content)
        detector = pipeline.get_detector()
        faces = detector.detect(image)
        self.assertGreaterEqual(len(faces), 1)
        crop = pipeline.crop_face_square(image, faces[0]["box"])
        self.assertEqual(crop.shape[0], crop.shape[1])

    def test_enrollment_and_attendance_embeddings_are_identical(self):
        encrypted, _ = create_embedding(self.content)
        stored = decrypt_embedding(encrypted)
        image = _decode_frame(self.content)
        detector, recognizer = pipeline.get_models()
        result = _match_face(detector.detect(image)[0], image, recognizer, {1: [stored]},
                             {1: {"id": 1}}, 0.99)
        self.assertEqual(result["status"], "recognized")
        self.assertGreater(result["similarity"], 0.9999)


if __name__ == "__main__":
    unittest.main()
