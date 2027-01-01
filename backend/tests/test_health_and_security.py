import os
from datetime import timedelta
import unittest

os.environ.setdefault("JWT_SECRET_KEY", "unit-test-secret-not-for-use-outside-tests-123456")

from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.main import app, health


class HealthAndSecurityTests(unittest.TestCase):
    def test_health_endpoint(self):
        self.assertEqual(health(), {"status": "ok"})

    def test_application_registers_stage_routes(self):
        paths = app.openapi()["paths"]
        for path in ("/api/auth/login", "/api/dashboard/summary", "/api/students", "/api/students/{student_id}/photo",
                     "/api/classrooms", "/api/classrooms/{classroom_id}/teacher",
                     "/api/students/{student_id}/enroll-face", "/api/students/{student_id}/face-enrollment-status",
                     "/api/attendance-sessions", "/api/attendance-sessions/{session_id}/start",
                     "/api/classrooms/{classroom_id}/attendance-sessions",
                     "/api/attendance-sessions/{session_id}/recognize",
                     "/api/face/detect",
                     "/api/attendance-sessions/{session_id}/live-results",
                     "/api/attendance/manual", "/api/attendance/{attendance_id}/audit",
                     "/api/attendance-sessions/{session_id}/finalize", "/api/reports/overview",
                     "/api/reports/export/csv", "/api/reports/export/pdf"):
            self.assertIn(path, paths)

    def test_password_hash_is_one_way_and_verifiable(self):
        hashed = hash_password("A-long-test-password-123")
        self.assertNotEqual(hashed, "A-long-test-password-123")
        self.assertTrue(verify_password("A-long-test-password-123", hashed))
        self.assertFalse(verify_password("incorrect", hashed))

    def test_access_token_validity_and_expiration(self):
        token = create_access_token("123", timedelta(minutes=5))
        self.assertEqual(decode_access_token(token)["sub"], "123")
        expired = create_access_token("123", timedelta(minutes=-1))
        with self.assertRaises(ValueError):
            decode_access_token(expired)


if __name__ == "__main__":
    unittest.main()
