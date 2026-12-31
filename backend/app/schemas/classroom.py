import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ClassroomCreate(BaseModel):
    class_name: str = Field(min_length=1, max_length=100)
    section: str = Field(min_length=1, max_length=30)
    academic_year: str = Field(min_length=9, max_length=9)
    room_number: str | None = Field(default=None, max_length=50)
    teacher_id: int | None = None
    is_active: bool = True

    @field_validator("class_name", "section", "room_number", mode="before")
    @classmethod
    def trim_strings(cls, value):
        if isinstance(value, str):
            value = value.strip() or (None if value == "" else value)
        return value

    @field_validator("academic_year")
    @classmethod
    def valid_academic_year(cls, value):
        if not re.fullmatch(r"\d{4}-\d{4}", value) or int(value[5:]) != int(value[:4]) + 1:
            raise ValueError("academic_year must use consecutive years, such as 2026-2027")
        return value


class ClassroomUpdate(BaseModel):
    class_name: str | None = Field(default=None, min_length=1, max_length=100)
    section: str | None = Field(default=None, min_length=1, max_length=30)
    academic_year: str | None = Field(default=None, min_length=9, max_length=9)
    room_number: str | None = Field(default=None, max_length=50)
    teacher_id: int | None = None
    is_active: bool | None = None

    @field_validator("class_name", "section", "room_number", mode="before")
    @classmethod
    def trim_strings(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("academic_year")
    @classmethod
    def valid_academic_year(cls, value):
        if value is not None and (not re.fullmatch(r"\d{4}-\d{4}", value) or int(value[5:]) != int(value[:4]) + 1):
            raise ValueError("academic_year must use consecutive years, such as 2026-2027")
        return value

    @model_validator(mode="after")
    def reject_null_required_values(self):
        for name in ("class_name", "section", "academic_year", "is_active"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class TeacherAssignment(BaseModel):
    teacher_id: int | None


class ClassroomStatus(BaseModel):
    is_active: bool


class TeacherBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    email: str


class ClassroomRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    class_name: str
    section: str
    academic_year: str
    room_number: str | None
    teacher_id: int | None
    teacher: TeacherBrief | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ClassroomPage(BaseModel):
    items: list[ClassroomRead]
    total: int
    limit: int
    offset: int
