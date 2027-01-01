"""Recognition pipeline checks that do not use student photos or model retraining."""
from datetime import date, datetime, timedelta, timezone
from os import environ
import threading
import unittest
from unittest.mock import Mock, patch

import cv2
from cryptography.fernet import Fernet
import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.ai.detector import FaceDetector
from app.ai.recognizer import FaceRecognizer, TEMPLATE
from app.ai.pipeline import crop_face_square
from app.core.config import get_settings
from app.models import AttendanceSession, Base, Classroom, FaceEmbedding, Student, User
from app.services.attendance_recognition_service import _load_context, _match_face
from app.services.face_service import MODEL_VERSION, create_embedding, decrypt_embedding, detect_faces


class RecognitionPipelineTests(unittest.TestCase):
    def setUp(self):
        self.previous_key = environ.get("FACE_EMBEDDING_ENCRYPTION_KEY")
        environ["FACE_EMBEDDING_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")
        get_settings.cache_clear()

    def tearDown(self):
        if self.previous_key is None:
            environ.pop("FACE_EMBEDDING_ENCRYPTION_KEY", None)
        else:
            environ["FACE_EMBEDDING_ENCRYPTION_KEY"] = self.previous_key
        get_settings.cache_clear()

    def test_keras_detector_decodes_boxes_and_square_crop(self):
        detector = object.__new__(FaceDetector)
        detector.conf_threshold = 0.5
        detector.nms_iou = 0.4
        detector._lock = threading.Lock()
        logits = np.full((1, 10, 10, 5), -20, dtype=np.float32)
        logits[0, 2, 3] = [10, 0, 0, -1, -1]
        detector.model = Mock()
        detector.model.return_value.numpy.return_value = logits
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        faces = detector._detect_one(image)
        self.assertEqual(len(faces), 1)
        self.assertGreater(faces[0]["confidence"], 0.99)
        self.assertTrue(all(0 <= coordinate <= 200 for coordinate in faces[0]["box"][::2]))
        crop = crop_face_square(image, faces[0]["box"])
        self.assertGreater(crop.size, 0)
        self.assertEqual(crop.shape[0], crop.shape[1])

    def test_keras_detector_scans_overlapping_tiles_for_wide_frames(self):
        detector = object.__new__(FaceDetector)
        detector.conf_threshold = 0.5
        detector.nms_iou = 0.4
        detector._lock = threading.Lock()
        logits = np.full((1, 10, 10, 5), -20, dtype=np.float32)
        logits[0, 5, 5] = [10, 0, 0, -2, -2]
        detector.model = Mock()
        detector.model.return_value.numpy.return_value = logits
        faces = detector.detect(np.zeros((360, 960, 3), dtype=np.uint8))
        self.assertGreaterEqual(detector.model.call_count, 4)
        self.assertEqual(len(faces), 4)
        self.assertTrue(all(0 <= face["box"][0] < face["box"][2] <= 960 for face in faces))
        self.assertEqual(FaceDetector._tile_positions(960, 360), [0, 200, 400, 600])

    def test_recognizer_averages_original_and_horizontal_flip(self):
        recognizer = object.__new__(FaceRecognizer)
        recognizer.device = "cpu"
        recognizer._lock = threading.Lock()
        first = np.zeros(512, dtype=np.float32); first[0] = 1
        second = np.zeros(512, dtype=np.float32); second[1] = 1
        recognizer._forward = Mock(side_effect=[__import__("torch").from_numpy(first[None]),
                                                __import__("torch").from_numpy(second[None])])
        image = np.full((112, 112, 3), 120, dtype=np.uint8)
        embedding = recognizer.embed(image)
        self.assertEqual(recognizer._forward.call_count, 2)
        np.testing.assert_allclose(embedding[:2], [2**-0.5, 2**-0.5], atol=1e-6)
        self.assertAlmostEqual(float(np.linalg.norm(embedding)), 1.0, places=6)

    def test_alignment_is_umeyama_fit_to_the_existing_template(self):
        source = (TEMPLATE.astype(np.float64) - np.array([17.0, 23.0])) / 1.7
        image = np.zeros((160, 160, 3), dtype=np.uint8)
        with patch("app.ai.recognizer.cv2.warpAffine", side_effect=lambda _image, matrix, size: matrix.copy()) as warp:
            matrix = FaceRecognizer.align(image, source)
        mapped = cv2.transform(source.astype(np.float32).reshape(1, -1, 2), matrix)[0]
        np.testing.assert_allclose(mapped, TEMPLATE, atol=2e-4)
        self.assertEqual(warp.call_args.args[2], (112, 112))

    def test_keras_detection_response_uses_decoded_image_pixel_coordinates(self):
        image = np.random.default_rng(12).integers(0, 255, (120, 200, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", image)
        self.assertTrue(ok)
        box = [10.0, 15.0, 90.0, 95.0]
        detector = Mock()
        detector.detect.return_value = [{"box": box, "confidence": 0.91}]
        with patch("app.services.face_service.get_detector", return_value=detector):
            result = detect_faces(encoded.tobytes())
        self.assertEqual(result["coordinate_space"], "image_pixels")
        self.assertEqual((result["image_width"], result["image_height"]), (200, 120))
        self.assertEqual(result["faces"][0]["bbox"], box)
        self.assertNotIn("landmarks", result["faces"][0])

    def test_enrollment_embedding_is_compatible_with_live_match_and_encrypted(self):
        pixels = np.random.default_rng(4).integers(0, 255, (240, 240, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", pixels)
        self.assertTrue(ok)
        vector = np.zeros(512, dtype=np.float32); vector[11] = 1
        aligned = np.random.default_rng(9).integers(0, 255, (112, 112, 3), dtype=np.uint8)
        detector = Mock(); detector.detect.return_value = [{
            "box": [10.0, 10.0, 220.0, 220.0], "landmarks": np.ones((5, 2), np.float32), "confidence": 0.97,
        }]
        recognizer = Mock()
        recognizer.align.return_value = aligned
        recognizer.embed.return_value = vector
        recognizer.match = FaceRecognizer.match
        with patch("app.services.face_service.get_models", return_value=(detector, recognizer)):
            encrypted, version = create_embedding(encoded.tobytes())
        self.assertEqual(version, MODEL_VERSION)
        stored = decrypt_embedding(encrypted)
        self.assertFalse(np.array_equal(encrypted, stored.astype("<f4").tobytes()))
        live = _match_face({"box": [10, 10, 220, 220], "landmarks": np.ones((5, 2), np.float32)},
                           pixels, recognizer, {21: [stored]},
                           {21: {"id": 21, "student_code": "T-21", "full_name": "Test Person"}}, 0.50)
        self.assertEqual(live["status"], "recognized")
        self.assertEqual(live["student"]["student_code"], "T-21")
        self.assertEqual(recognizer.embed.call_count, 2)

    def test_different_identity_is_rejected_at_configured_threshold(self):
        query = np.zeros(512, dtype=np.float32); query[0] = 1
        other = np.zeros(512, dtype=np.float32); other[1] = 1
        result = FaceRecognizer.match(query, {72: [other]}, 0.50)
        self.assertIsNone(result["student_id"])
        self.assertEqual(result["best_student_id"], 72)
        self.assertAlmostEqual(result["similarity"], 0.0)

    def test_threshold_candidates_are_applied_without_choosing_a_calibration(self):
        query = np.zeros(512, dtype=np.float32); query[0] = 1
        candidate = np.zeros(512, dtype=np.float32); candidate[0] = 0.39
        candidate[1] = np.sqrt(1 - 0.39 ** 2)
        scores = {threshold: FaceRecognizer.match(query, {5: [candidate]}, threshold)["student_id"]
                  for threshold in (0.50, 0.40, 0.37)}
        self.assertIsNone(scores[0.50])
        self.assertIsNone(scores[0.40])
        self.assertEqual(scores[0.37], 5)

    def test_gallery_filters_inactive_wrong_classroom_and_old_model_embeddings(self):
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        try:
            with Session(engine) as db:
                teacher = User(full_name="Teacher", username="pipeline-teacher", email="pipeline@test.invalid",
                               hashed_password="not-a-password-hash", role="teacher")
                room = Classroom(class_name="Grade 8", section="A", academic_year="2026-2027", teacher=teacher)
                other_room = Classroom(class_name="Grade 9", section="B", academic_year="2026-2027")
                student = Student(student_code="P-1", first_name="Test", last_name="Student", classroom=room)
                inactive_enrollment = Student(student_code="P-2", first_name="Inactive", last_name="Embedding", classroom=room)
                foreign_student = Student(student_code="P-3", first_name="Other", last_name="Room", classroom=other_room)
                start = datetime.now(timezone.utc)
                session = AttendanceSession(classroom=room, session_name="Live", session_date=date.today(),
                                            start_time=start, end_time=start + timedelta(hours=1),
                                            status="active", creator=teacher)
                key_vector = np.zeros(512, dtype=np.float32); key_vector[0] = 1
                cipher = __import__("app.services.face_service", fromlist=["encrypt_embedding"]).encrypt_embedding(key_vector)
                db.add_all([teacher, room, other_room, student, inactive_enrollment, foreign_student, session])
                db.flush()
                db.add_all([
                    FaceEmbedding(student_id=student.id, embedding=cipher, model_version=MODEL_VERSION, is_active=True),
                    FaceEmbedding(student_id=inactive_enrollment.id, embedding=cipher, model_version=MODEL_VERSION, is_active=False),
                    FaceEmbedding(student_id=foreign_student.id, embedding=cipher, model_version=MODEL_VERSION, is_active=True),
                    FaceEmbedding(student_id=student.id, embedding=cipher, model_version="legacy-version", is_active=True),
                ])
                db.commit()
                with patch("app.services.attendance_recognition_service.decrypt_embedding",
                           wraps=decrypt_embedding) as decrypt:
                    classroom_id, _start, gallery, names, diagnostics = _load_context(db, session.id, teacher)
                    _load_context(db, session.id, teacher)
                    self.assertEqual(decrypt.call_count, 1)
                self.assertEqual(classroom_id, room.id)
                self.assertEqual(set(gallery), {student.id})
                self.assertEqual(set(names), {student.id})
                self.assertEqual(diagnostics["active_students_in_classroom"], 2)
                self.assertEqual(diagnostics["compatible_active_embeddings_in_classroom"], 1)
                self.assertEqual(diagnostics["model_mismatch_active_embeddings_in_classroom"], 1)
                self.assertEqual(diagnostics["inactive_embeddings_in_classroom"], 1)
                self.assertEqual(diagnostics["active_embeddings_outside_classroom"], 1)
                student.status = "inactive"
                db.commit()
                _classroom_id, _start, refreshed_gallery, _names, refreshed_diagnostics = _load_context(
                    db, session.id, teacher)
                self.assertEqual(refreshed_gallery, {})
                self.assertEqual(refreshed_diagnostics["active_embeddings_for_inactive_students"], 2)
        finally:
            Base.metadata.drop_all(engine)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
