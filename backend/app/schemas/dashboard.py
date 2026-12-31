from pydantic import BaseModel


class DashboardSummary(BaseModel):
    total_active_students: int
    total_classrooms: int
    total_active_users: int
    today_attendance_count: int
    today_present_count: int
    today_late_count: int
    today_absent_count: int
