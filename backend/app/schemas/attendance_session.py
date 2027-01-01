from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator


class AttendanceSessionCreate(BaseModel):
    classroom_id: int
    session_name: str = Field(min_length=1, max_length=100)
    session_date: date
    start_time: datetime
    end_time: datetime

    @model_validator(mode="after")
    def time_order(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be later than start_time")
        if self.start_time.utcoffset() is None or self.end_time.utcoffset() is None:
            raise ValueError("start_time and end_time must include a timezone")
        return self


class AttendanceSessionUpdate(BaseModel):
    session_name: str | None = Field(default=None, min_length=1, max_length=100)
    session_date: date | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None

    @model_validator(mode="after")
    def reject_null_required_values(self):
        if "session_name" in self.model_fields_set and self.session_name is None:
            raise ValueError("session_name cannot be null")
        return self


class AttendanceSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    classroom_id: int
    session_name: str
    session_date: date
    start_time: datetime
    end_time: datetime
    status: str
    created_by: int | None
    created_at: datetime
    updated_at: datetime
    classroom_name: str | None = None
    creator_name: str | None = None
    finalized_at: datetime | None = None
    finalized_by: int | None = None


class AttendanceSessionPage(BaseModel):
    items: list[AttendanceSessionRead]
    total: int
    limit: int
    offset: int


class AttendanceSummary(BaseModel):
    session_id: int
    classroom_id: int
    enrolled_students: int
    recorded: int
    present: int
    late: int
    absent: int
    excused: int
    recognized_face_count: int = 0
    unknown_face_count: int = 0
    low_confidence_face_count: int = 0
    invalid_face_count: int = 0
    finalized_at: datetime | None = None


class RecognitionStatistics(BaseModel):
    session_id: int
    classroom_id: int
    total_students: int
    recognized_students: int
    present_students: int
    late_students: int
    absent_students: int
    unknown_faces_detected: int
    low_confidence_faces: int
    invalid_faces: int
    metric: str
    threshold: float
    threshold_validated: bool
