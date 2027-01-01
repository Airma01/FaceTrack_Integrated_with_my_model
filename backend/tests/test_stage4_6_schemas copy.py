from datetime import date, datetime, timedelta, timezone
from os import environ
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
import numpy as np
from unittest.mock import Mock
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.schemas.attendance_session import AttendanceSessionCreate
from app.schemas.classroom import ClassroomCreate
from app.models import Base, Classroom
from app.routes.classrooms import save_room
from app.services.face_service import decrypt_embedding, encrypt_embedding
from app.ai.pipeline import YuNetDetector
from app.ai.recognizer import FaceRecognizer
from app.routes.reports import export_csv, export_pdf
from app.services.report_service import _percentage
from app.models import User


class StageSchemaAndBiometricCryptoTests(unittest.TestCase):
    def test_classroom_save_helper_persists_new_and_updated_rooms(self):
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        try:
            with Session(engine) as db:
                room = Classroom(class_name="Grade 7", section="C", academic_year="2026-2027")
                saved = save_room(db, room)
                self.assertIsNotNone(saved.id)
                self.assertIsNotNone(saved.updated_at)
                saved.room_number = "Lab 2"
                changed = save_room(db, saved)
                self.assertEqual(changed.room_number, "Lab 2")
        finally:
            Base.metadata.drop_all(engine)
            engine.dispose()

    def test_academic_year_requires_consecutive_years(self):
        with self.assertRaises(ValidationError):
            ClassroomCreate(class_name="Grade 4", section="A", academic_year="2026-2028")
        self.assertEqual(ClassroomCreate(class_name="Grade 4", section="A", academic_year="2026-2027").academic_year,
                         "2026-2027")

    def test_session_requires_timezone_and_valid_order(self):
        with self.assertRaises(ValidationError):
            AttendanceSessionCreate(classroom_id=1, session_name="Morning", session_date=date.today(),
                                    start_time=datetime(2026, 1, 1, 8), end_time=datetime(2026, 1, 1, 9))
        with self.assertRaises(ValidationError):
            AttendanceSessionCreate(classroom_id=1, session_name="Morning", session_date=date.today(),
                                    start_time=datetime(2026, 1, 1, 9, tzinfo=timezone.utc),
                                    end_time=datetime(2026, 1, 1, 8, tzinfo=timezone.utc))
        self.assertEqual(AttendanceSessionCreate(classroom_id=1, session_name="Morning", session_date=date.today(),
                                                 start_time=datetime.now(timezone.utc),
                                                 end_time=datetime.now(timezone.utc) + timedelta(hours=1)).session_name,
                         "Morning")

    def test_face_embedding_encryption_round_trips_without_exposing_vector(self):
        prior = environ.get("FACE_EMBEDDING_ENCRYPTION_KEY")
        environ["FACE_EMBEDDING_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")
        get_settings.cache_clear()
        try:
            vector = np.arange(512, dtype=np.float32)
            vector /= np.linalg.norm(vector)
            ciphertext = encrypt_embedding(vector)
            self.assertNotEqual(ciphertext, vector.astype("<f4").tobytes())
            np.testing.assert_allclose(decrypt_embedding(ciphertext), vector, rtol=0, atol=1e-7)
        finally:
            if prior is None:
                environ.pop("FACE_EMBEDDING_ENCRYPTION_KEY", None)
            else:
                environ["FACE_EMBEDDING_ENCRYPTION_KEY"] = prior
            get_settings.cache_clear()

    def test_yunet_landmarks_keep_their_native_order(self):
        row = np.asarray([[10, 10, 100, 100, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 0.9]], dtype=np.float32)
        detector = YuNetDetector()
        detector._net = Mock()
        detector._net.detect.return_value = (1, row)
        face = detector.detect(np.zeros((240, 320, 3), np.uint8))[0]
        np.testing.assert_array_equal(face["landmarks"], row[0, 4:14].reshape(5, 2))

    def test_cosine_gallery_match_uses_normalized_dot_product_and_threshold(self):
        query = np.zeros(512, dtype=np.float32); query[0] = 1
        close = np.zeros(512, dtype=np.float32); close[0] = 0.8; close[1] = 0.6
        far = np.zeros(512, dtype=np.float32); far[1] = 1
        accepted = FaceRecognizer.match(query, {12: [close], 13: [far]}, 0.75)
        rejected = FaceRecognizer.match(query, {12: [close], 13: [far]}, 0.85)
        self.assertEqual(accepted["student_id"], 12)
        self.assertAlmostEqual(accepted["similarity"], 0.8)
        self.assertIsNone(rejected["student_id"])
        self.assertAlmostEqual(rejected["similarity"], 0.8)

    def test_report_percentage_excludes_excused_and_unfinalized_slots_are_not_in_counts(self):
        percentage, denominator = _percentage({"present": 6, "late": 2, "absent": 1, "excused": 1}, 10)
        self.assertEqual(denominator, 9)
        self.assertAlmostEqual(percentage, 88.89)

    def test_csv_and_pdf_report_exports_render_filtered_database_rows(self):
        record = {"student_code": "T-1", "student_name": "Sample Student", "classroom_name": "Grade 1 · A",
                  "session_date": date(2026, 10, 2), "session_name": "Morning", "check_in_time": None,
                  "status": "present", "recognition_method": "manual"}
        user = User(role="admin")
        with patch("app.services.report_service.attendance_rows", return_value={"items": [record]}):
            csv_response = export_csv(None, None, None, None, None, None, object(), user)
            pdf_response = export_pdf(None, None, None, None, None, None, object(), user)
        self.assertIn("Sample Student", csv_response.body.decode("utf-8-sig"))
        self.assertEqual(csv_response.media_type, "text/csv; charset=utf-8")
        self.assertTrue(pdf_response.body.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
