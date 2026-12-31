"""Integration tests against a dedicated PostgreSQL database.

Set TEST_DATABASE_URL to a database whose name ends in ``_test``. The test
suite creates and drops its own schema tables in that database.
"""
from datetime import date, datetime, timedelta, timezone
import os
import unittest

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Attendance, AttendanceSession, Base, Classroom, FaceEmbedding, Student, User


TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@unittest.skipUnless(TEST_DATABASE_URL, "set TEST_DATABASE_URL to a dedicated PostgreSQL *_test database")
class PostgreSQLModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = make_url(TEST_DATABASE_URL)
        if url.get_backend_name() != "postgresql":
            raise RuntimeError("TEST_DATABASE_URL must use PostgreSQL")
        if not (url.database or "").endswith("_test"):
            raise RuntimeError("TEST_DATABASE_URL database name must end in _test")
        cls.engine = create_engine(url, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "engine"):
            Base.metadata.drop_all(cls.engine)
            cls.engine.dispose()

    def setUp(self):
        self.connection = self.engine.connect()
        self.transaction = self.connection.begin()
        self.db = Session(bind=self.connection, expire_on_commit=False)
        self.user = User(full_name="Test Teacher", username="teacher-test", email="teacher@test.invalid",
                         hashed_password="not-a-real-password-hash")
        self.room = Classroom(class_name="Grade Test", section="A", academic_year="2026-2027", teacher=self.user)
        self.student = Student(student_code="TEST-001", first_name="Test", last_name="Student", classroom=self.room)
        self.db.add_all([self.user, self.room, self.student])
        self.db.flush()
        start = datetime.now(timezone.utc)
        self.attendance_session = AttendanceSession(classroom=self.room, session_name="Test session",
            session_date=date.today(), start_time=start, end_time=start + timedelta(hours=1), created_by=self.user.id)
        self.db.add(self.attendance_session)
        self.db.flush()

    def tearDown(self):
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def test_application_tables_are_created_and_embedding_uses_large_binary(self):
        inspector = inspect(self.engine)
        expected = {"students", "face_embeddings", "users", "classrooms", "attendance_sessions", "attendance", "attendance_audit_logs"}
        self.assertTrue(expected.issubset(set(inspector.get_table_names())))
        embedding_column = next(c for c in inspector.get_columns("face_embeddings") if c["name"] == "embedding")
        self.assertEqual(type(embedding_column["type"]).__name__.lower(), "bytea")
        self.assertIsInstance(FaceEmbedding.__table__.c.embedding.type, __import__("sqlalchemy").LargeBinary)

    def test_create_student_user_and_classroom_relationships(self):
        self.assertIsNotNone(self.student.id)
        self.assertIs(self.student.classroom, self.room)
        self.assertIs(self.room.teacher, self.user)

    def test_classroom_session_and_attendance_relationships(self):
        record = Attendance(student=self.student, session=self.attendance_session,
                            status="present", recognition_method="manual")
        self.db.add(record)
        self.db.flush()
        self.assertIs(record.student, self.student)
        self.assertIs(record.session, self.attendance_session)
        self.assertIn(record, self.student.attendance_records)

    def test_unique_student_code(self):
        self.db.add(Student(student_code=self.student.student_code, first_name="Other", last_name="Student"))
        with self.assertRaises(IntegrityError):
            self.db.flush()

    def test_unique_classroom_combination(self):
        self.db.add(Classroom(class_name=self.room.class_name, section=self.room.section,
                              academic_year=self.room.academic_year))
        with self.assertRaises(IntegrityError):
            self.db.flush()

    def test_duplicate_attendance_is_prevented(self):
        self.db.add(Attendance(student=self.student, session=self.attendance_session))
        self.db.flush()
        self.db.add(Attendance(student=self.student, session=self.attendance_session))
        with self.assertRaises(IntegrityError):
            self.db.flush()

    def test_invalid_session_time_is_rejected(self):
        start = datetime.now(timezone.utc)
        with self.assertRaisesRegex(ValueError, "end_time"):
            AttendanceSession(classroom=self.room, session_name="Bad", session_date=date.today(),
                              start_time=start, end_time=start)

    def test_invalid_confidence_score_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "confidence_score"):
            Attendance(confidence_score=1.1)

    def test_student_session_classroom_consistency_is_enforced(self):
        other_room = Classroom(class_name="Grade Other", section="B", academic_year="2026-2027")
        other_student = Student(student_code="TEST-002", first_name="Other", last_name="Student", classroom=other_room)
        self.db.add_all([other_room, other_student])
        self.db.flush()
        self.db.add(Attendance(student=other_student, session=self.attendance_session))
        with self.assertRaisesRegex(ValueError, "student must belong"):
            self.db.flush()

    def test_foreign_key_integrity(self):
        self.db.add(Student(student_code="TEST-003", first_name="Orphan", last_name="Student", classroom_id=999999))
        with self.assertRaises(IntegrityError):
            self.db.flush()


if __name__ == "__main__":
    unittest.main()
