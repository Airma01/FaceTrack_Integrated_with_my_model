"""Report service tests using an isolated in-memory SQLite database."""
from datetime import date, datetime, timedelta, timezone
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Attendance, AttendanceSession, Base, Classroom, Student, User
from app.services.report_service import overview


class ReportOverviewTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)

        admin = User(full_name="Test Admin", username="report-admin", email="report-admin@test.invalid",
                     hashed_password="not-a-password-hash", role="admin")
        teacher_a = User(full_name="Teacher A", username="report-teacher-a", email="report-teacher-a@test.invalid",
                         hashed_password="not-a-password-hash", role="teacher")
        teacher_b = User(full_name="Teacher B", username="report-teacher-b", email="report-teacher-b@test.invalid",
                         hashed_password="not-a-password-hash", role="teacher")
        self.db.add_all([admin, teacher_a, teacher_b])
        self.db.flush()

        room_a = Classroom(class_name="Grade 7", section="A", academic_year="2026-2027",
                           teacher_id=teacher_a.id, is_active=True)
        room_b = Classroom(class_name="Grade 8", section="B", academic_year="2026-2027",
                           teacher_id=teacher_b.id, is_active=True)
        inactive_room = Classroom(class_name="Grade 9", section="C", academic_year="2026-2027",
                                  teacher_id=teacher_a.id, is_active=False)
        self.db.add_all([room_a, room_b, inactive_room])
        self.db.flush()

        student_a1 = Student(student_code="REPORT-A1", first_name="A", last_name="One",
                             classroom_id=room_a.id, status="active")
        student_a2 = Student(student_code="REPORT-A2", first_name="A", last_name="Two",
                             classroom_id=room_a.id, status="active")
        student_a3 = Student(student_code="REPORT-A3", first_name="A", last_name="Inactive",
                             classroom_id=room_a.id, status="inactive")
        student_b1 = Student(student_code="REPORT-B1", first_name="B", last_name="One",
                             classroom_id=room_b.id, status="active")
        inactive_student = Student(student_code="REPORT-C1", first_name="C", last_name="One",
                                   classroom_id=inactive_room.id, status="active")
        self.db.add_all([student_a1, student_a2, student_a3, student_b1, inactive_student])
        self.db.flush()

        start = datetime.now(timezone.utc)
        session_a = AttendanceSession(classroom_id=room_a.id, session_name="A final", session_date=date.today(),
            start_time=start, end_time=start + timedelta(hours=1), status="completed",
            created_by=teacher_a.id, finalized_at=start, finalized_by=teacher_a.id)
        session_b = AttendanceSession(classroom_id=room_b.id, session_name="B final", session_date=date.today(),
            start_time=start, end_time=start + timedelta(hours=1), status="completed",
            created_by=teacher_b.id, finalized_at=start, finalized_by=teacher_b.id)
        self.db.add_all([session_a, session_b])
        self.db.flush()
        self.db.add_all([
            Attendance(student_id=student_a1.id, session_id=session_a.id, status="present", recognition_method="manual"),
            Attendance(student_id=student_a2.id, session_id=session_a.id, status="absent", recognition_method="manual"),
            Attendance(student_id=student_b1.id, session_id=session_b.id, status="late", recognition_method="manual"),
        ])
        self.db.flush()
        self.admin = admin
        self.teacher = teacher_a

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_admin_overview_counts_all_active_classrooms_and_students(self):
        result = overview(self.db, self.admin)

        self.assertEqual(result["total_classrooms"], 2)
        self.assertEqual(result["total_students"], 3)
        self.assertEqual(result["attendance_records"], 3)
        self.assertEqual((result["present"], result["late"], result["absent"]), (1, 1, 1))
        self.assertEqual(result["attendance_percentage"], 66.67)
        self.assertEqual({row["classroom_name"] for row in result["by_classroom"]},
                         {"Grade 7 · A", "Grade 8 · B"})

    def test_teacher_overview_is_limited_to_assigned_active_classrooms(self):
        result = overview(self.db, self.teacher)

        self.assertEqual(result["total_classrooms"], 1)
        self.assertEqual(result["total_students"], 2)
        self.assertEqual(result["attendance_records"], 2)
        self.assertEqual((result["present"], result["late"], result["absent"]), (1, 0, 1))
        self.assertEqual(result["attendance_percentage"], 50.0)
        self.assertEqual([row["classroom_name"] for row in result["by_classroom"]], ["Grade 7 · A"])


if __name__ == "__main__":
    unittest.main()
