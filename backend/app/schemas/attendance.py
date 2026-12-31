from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AttendanceManualCreate(BaseModel):
    student_id: int
    session_id: int
    status: str
    check_in_time: datetime | None = None
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("status")
    @classmethod
    def valid_status(cls, value):
        if value not in {"present", "late", "absent", "excused"}:
            raise ValueError("status must be present, late, absent or excused")
        return value

    @field_validator("check_in_time")
    @classmethod
    def aware_check_in(cls, value):
        if value is not None and value.utcoffset() is None:
            raise ValueError("check_in_time must include a timezone")
        return value


class AttendanceUpdate(BaseModel):
    status: str
    check_in_time: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("status")
    @classmethod
    def valid_status(cls, value):
        if value not in {"present", "late", "absent", "excused"}:
            raise ValueError("status must be present, late, absent or excused")
        return value

    @field_validator("check_in_time")
    @classmethod
    def aware_check_in(cls, value):
        if value is not None and value.utcoffset() is None:
            raise ValueError("check_in_time must include a timezone")
        return value


class AttendanceStatusUpdate(BaseModel):
    status: str
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("status")
    @classmethod
    def valid_status(cls, value):
        if value not in {"present", "late", "absent", "excused"}:
            raise ValueError("status must be present, late, absent or excused")
        return value


class AttendanceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_id: int
    session_id: int
    status: str
    check_in_time: datetime | None
    recognition_method: str | None
    confidence_score: float | None
    recorded_by: int | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    student_code: str | None = None
    student_name: str | None = None
    classroom_id: int | None = None
    classroom_name: str | None = None
    session_name: str | None = None
    session_date: date | None = None
    recorder_name: str | None = None


class AttendancePage(BaseModel):
    items: list[AttendanceRead]
    total: int
    limit: int
    offset: int


class UnmarkedStudent(BaseModel):
    id: int
    student_code: str
    full_name: str


class UnmarkedStudents(BaseModel):
    session_id: int
    finalized: bool
    items: list[UnmarkedStudent]
    total: int


class FinalizeAttendanceRequest(BaseModel):
    confirm_absent: bool


class FinalizeAttendanceResponse(BaseModel):
    session_id: int
    finalized: bool
    already_finalized: bool
    absent_records_created: int


class AttendanceAuditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    attendance_id: int
    changed_by: int | None
    action: str
    old_status: str | None
    new_status: str
    old_recognition_method: str | None
    new_recognition_method: str | None
    reason: str | None
    created_at: datetime
