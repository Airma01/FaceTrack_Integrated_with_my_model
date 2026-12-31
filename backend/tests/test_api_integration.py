"""API integration tests that only run against an explicitly named PostgreSQL test DB."""
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
import os
from pathlib import Path
import unittest
import uuid

os.environ.setdefault("JWT_SECRET_KEY", "api-test-secret-not-for-production-1234567890")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from PIL import Image

from app.core.security import create_access_token, hash_password
from app.core.config import get_settings
from app.database import get_db
from app.main import app
from app.models import Attendance, AttendanceSession, Base, Classroom, Student, User

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@unittest.skipUnless(TEST_DATABASE_URL, "set TEST_DATABASE_URL to a dedicated PostgreSQL *_test database")
class StageApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = make_url(TEST_DATABASE_URL)
        if url.get_backend_name() != "postgresql" or not (url.database or "").endswith("_test"):
            raise RuntimeError("TEST_DATABASE_URL must be a dedicated PostgreSQL database ending in _test")
        cls.engine = create_engine(url, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "engine"):
            Base.metadata.drop_all(cls.engine)
            cls.engine.dispose()

    def setUp(self):
        self.suffix = uuid.uuid4().hex[:10]
        with Session(self.engine) as db:
            self.admin = User(full_name="API Admin", username=f"admin-{self.suffix}",
                              email=f"admin-{self.suffix}@example.test", hashed_password=hash_password("TestPassword-12345"),
                              role="admin")
            self.teacher = User(full_name="API Teacher", username=f"teacher-{self.suffix}",
                                email=f"teacher-{self.suffix}@example.test", hashed_password=hash_password("TestPassword-12345"),
                                role="teacher")
            self.room = Classroom(class_name=f"Grade-{self.suffix}", section="A", academic_year="2026-2027", teacher=self.teacher)
            self.student = Student(student_code=f"S-{self.suffix}", first_name="Mina", last_name="Test", classroom=self.room)
            db.add_all([self.admin, self.teacher, self.room, self.student])
            db.flush()
            now = datetime.now(timezone.utc)
            self.session = AttendanceSession(classroom=self.room, session_name="API test session", session_date=date.today(),
                                             start_time=now, end_time=now + timedelta(hours=1), created_by=self.admin.id)
            db.add(self.session)
            db.flush()
            db.add(Attendance(student=self.student, session=self.session, status="present"))
            db.commit()
            self.admin_id, self.teacher_id = self.admin.id, self.teacher.id
            self.room_id, self.student_id, self.session_id = self.room.id, self.student.id, self.session.id

        def override_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        photo_names = []
        with Session(self.engine) as db:
            extra_sessions = select(AttendanceSession.id).join(Classroom).where(
                Classroom.class_name.like(f"%-{self.suffix}%"), AttendanceSession.id != self.session_id)
            db.execute(delete(Attendance).where(Attendance.session_id.in_(extra_sessions)))
            db.execute(delete(AttendanceSession).where(AttendanceSession.id.in_(extra_sessions)))
            db.execute(delete(Attendance).where(Attendance.session_id == self.session_id))
            db.execute(delete(AttendanceSession).where(AttendanceSession.id == self.session_id))
            student_filter = Student.student_code.like(f"%-{self.suffix}%")
            photo_names = db.scalars(select(Student.photo_path).where(student_filter, Student.photo_path.is_not(None))).all()
            db.execute(delete(Student).where(student_filter))
            db.execute(delete(Classroom).where(Classroom.class_name.like(f"%-{self.suffix}%"), Classroom.id != self.room_id))
            db.execute(delete(Classroom).where(Classroom.id == self.room_id))
            db.execute(delete(User).where((User.id.in_([self.admin_id, self.teacher_id])) |
                                          User.username.like(f"created-{self.suffix}")))
            db.commit()
        root = Path(__file__).resolve().parents[1] / get_settings().student_photo_dir
        for name in photo_names:
            if name and Path(name).name == name:
                (root / name).unlink(missing_ok=True)

    def login(self, username):
        return self.client.post("/api/auth/login", json={"username": username, "password": "TestPassword-12345"})

    def test_login_success_invalid_login_and_me(self):
        response = self.login(f"admin-{self.suffix}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], "admin")
        self.assertNotIn("hashed_password", response.json())
        self.assertIn("facetrack_access_token", response.cookies)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "missing", "password": "wrong-password"}).status_code, 401)

    def test_expired_and_invalid_tokens_are_rejected(self):
        expired = create_access_token(str(self.admin_id), timedelta(seconds=-1))
        response = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
        self.assertEqual(response.status_code, 401)
        response = self.client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-token"})
        self.assertEqual(response.status_code, 401)

    def test_admin_user_management_is_role_restricted(self):
        self.login(f"teacher-{self.suffix}")
        self.assertEqual(self.client.get("/api/users").status_code, 403)
        self.client.post("/api/auth/logout")
        self.login(f"admin-{self.suffix}")
        response = self.client.post("/api/users", json={
            "full_name": "Created User", "username": f"created-{self.suffix}",
            "email": f"created-{self.suffix}@example.test", "password": "AnotherPassword-123", "role": "operator",
        })
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("hashed_password", response.json())

    def test_dashboard_uses_database_counts(self):
        self.login(f"admin-{self.suffix}")
        response = self.client.get("/api/dashboard/summary")
        self.assertEqual(response.status_code, 200)
        values = response.json()
        self.assertGreaterEqual(values["total_active_students"], 1)
        self.assertGreaterEqual(values["today_attendance_count"], 1)
        self.assertGreaterEqual(values["today_present_count"], 1)

    def test_student_create_list_search_update_archive_and_validation(self):
        self.login(f"admin-{self.suffix}")
        response = self.client.post("/api/students", json={
            "student_code": f"NEW-{self.suffix}", "first_name": "Ari", "last_name": "Learner",
            "email": "ari@example.test", "classroom_id": self.room_id,
        })
        self.assertEqual(response.status_code, 201)
        created = response.json()
        self.assertNotIn("face_embeddings", created)
        self.assertNotIn("photo_path", created)
        self.assertEqual(self.client.get("/api/students", params={"q": "Ari Learner"}).json()["total"], 1)
        self.assertEqual(self.client.get("/api/students/search", params={"q": f"NEW-{self.suffix}"}).json()["total"], 1)
        changed = self.client.put(f"/api/students/{created['id']}", json={"first_name": "Aria"})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["first_name"], "Aria")
        duplicate = self.client.post("/api/students", json={"student_code": f"S-{self.suffix}", "first_name": "Copy", "last_name": "Learner"})
        self.assertEqual(duplicate.status_code, 409)
        invalid_room = self.client.post("/api/students", json={"student_code": f"BAD-{self.suffix}", "first_name": "No", "last_name": "Room", "classroom_id": 987654321})
        self.assertEqual(invalid_room.status_code, 422)
        archived = self.client.patch(f"/api/students/{created['id']}/status", json={"status": "archived"})
        self.assertEqual(archived.status_code, 200)
        self.assertEqual(archived.json()["status"], "archived")

    def test_student_photo_upload_and_retrieval(self):
        self.login(f"admin-{self.suffix}")
        image_bytes = BytesIO()
        Image.new("RGB", (12, 12), color=(25, 90, 150)).save(image_bytes, format="PNG")
        image_bytes.seek(0)
        response = self.client.post(f"/api/students/{self.student_id}/photo", files={"file": ("student.png", image_bytes, "image/png")})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("photo_path", response.json())
        photo = self.client.get(f"/api/students/{self.student_id}/photo")
        self.assertEqual(photo.status_code, 200)
        self.assertEqual(photo.headers["content-type"], "image/png")
        invalid = self.client.post(f"/api/students/{self.student_id}/photo", files={"file": ("bad.txt", b"not an image", "text/plain")})
        self.assertEqual(invalid.status_code, 415)

    def test_classroom_management_and_teacher_permissions(self):
        self.login(f"admin-{self.suffix}")
        payload = {"class_name": f"Grade-{self.suffix}", "section": "B", "academic_year": "2026-2027", "room_number": "R-2"}
        created = self.client.post("/api/classrooms", json=payload)
        self.assertEqual(created.status_code, 201)
        room_id = created.json()["id"]
        self.assertEqual(self.client.post("/api/classrooms", json=payload).status_code, 409)
        self.assertEqual(self.client.get("/api/classrooms", params={"q": f"Grade-{self.suffix}"}).json()["total"], 2)
        assigned = self.client.put(f"/api/classrooms/{room_id}/teacher", json={"teacher_id": self.teacher_id})
        self.assertEqual(assigned.status_code, 200)
        self.assertEqual(assigned.json()["teacher"]["id"], self.teacher_id)
        changed = self.client.put(f"/api/classrooms/{room_id}", json={"room_number": "R-3"})
        self.assertEqual(changed.json()["room_number"], "R-3")
        self.assertEqual(self.client.get(f"/api/classrooms/{self.room_id}/students").json()["total"], 1)
        self.assertFalse(self.client.patch(f"/api/classrooms/{room_id}/status", json={"is_active": False}).json()["is_active"])
        self.client.post("/api/auth/logout")
        self.login(f"teacher-{self.suffix}")
        self.assertEqual(self.client.get(f"/api/classrooms/{room_id}").status_code, 200)
        self.assertEqual(self.client.post("/api/classrooms", json=payload).status_code, 403)
        self.assertEqual(self.client.get(f"/api/classrooms/{room_id}/students").status_code, 200)

    def test_face_enrollment_status_is_metadata_only_and_consent_gated(self):
        self.login(f"admin-{self.suffix}")
        status_response = self.client.get(f"/api/students/{self.student_id}/face-enrollment-status")
        self.assertEqual(status_response.status_code, 200)
        self.assertFalse(status_response.json()["has_active_enrollment"])
        metadata = self.client.get(f"/api/students/{self.student_id}/face-enrollments")
        self.assertEqual(metadata.status_code, 200)
        self.assertNotIn("embedding", metadata.text)
        rejected = self.client.post(f"/api/students/{self.student_id}/enroll-face", data={"consent_confirmed": "false"},
                                    files={"file": ("face.jpg", b"not-an-image", "image/jpeg")})
        self.assertEqual(rejected.status_code, 422)
        self.assertIn("consent", rejected.json()["detail"].lower())

    def test_attendance_session_validation_transitions_summary_and_teacher_scope(self):
        self.login(f"admin-{self.suffix}")
        base = {"classroom_id": self.room_id, "session_name": "Afternoon review", "session_date": date.today().isoformat(),
                "start_time": "2026-10-02T10:00:00+00:00", "end_time": "2026-10-02T11:00:00+00:00"}
        self.assertEqual(self.client.post("/api/attendance-sessions", json={**base, "end_time": base["start_time"]}).status_code, 422)
        self.assertEqual(self.client.post("/api/attendance-sessions", json={**base, "classroom_id": 987654321}).status_code, 422)
        created = self.client.post("/api/attendance-sessions", json=base)
        self.assertEqual(created.status_code, 201)
        session_id = created.json()["id"]
        filtered = self.client.get("/api/attendance-sessions", params={"classroom_id": self.room_id, "status": "scheduled"})
        self.assertGreaterEqual(filtered.json()["total"], 1)
        self.assertEqual(self.client.patch(f"/api/attendance-sessions/{session_id}/complete").status_code, 409)
        self.assertEqual(self.client.patch(f"/api/attendance-sessions/{session_id}/start").status_code, 200)
        self.assertEqual(self.client.patch(f"/api/attendance-sessions/{session_id}/start").status_code, 409)
        self.assertEqual(self.client.patch(f"/api/attendance-sessions/{session_id}/complete").status_code, 200)
        summary = self.client.get(f"/api/attendance-sessions/{session_id}/summary")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.json()["recorded"], 0)
        self.assertEqual(self.client.patch(f"/api/attendance-sessions/{session_id}/start").status_code, 409)
        self.client.post("/api/auth/logout")
        self.login(f"teacher-{self.suffix}")
        self.assertEqual(self.client.get(f"/api/classrooms/{self.room_id}/attendance-sessions").status_code, 200)
        self.assertEqual(self.client.get(f"/api/attendance-sessions/{session_id}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
