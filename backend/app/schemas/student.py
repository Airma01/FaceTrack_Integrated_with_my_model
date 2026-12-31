from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ClassroomBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    class_name: str
    section: str
    academic_year: str


class StudentFields(BaseModel):
    student_code: str = Field(min_length=1, max_length=50)
    first_name: str = Field(min_length=1, max_length=100)
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    gender: str | None = Field(default=None, max_length=20)
    date_of_birth: date | None = None
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = None
    classroom_id: int | None = None

    @field_validator("student_code", mode="before")
    @classmethod
    def trim_code(cls, value):
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("student_code is required")
        return value

    @field_validator("first_name", "last_name", mode="before")
    @classmethod
    def trim_required_names(cls, value):
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("name is required")
        return value

    @field_validator("date_of_birth")
    @classmethod
    def reject_future_birth_date(cls, value):
        if value and value > date.today():
            raise ValueError("date_of_birth cannot be in the future")
        return value


class StudentCreate(StudentFields):
    status: str = "active"

    @field_validator("status")
    @classmethod
    def active_or_archived(cls, value):
        if value not in {"active", "archived"}:
            raise ValueError("status must be active or archived")
        return value


class StudentUpdate(BaseModel):
    student_code: str | None = Field(default=None, min_length=1, max_length=50)
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    gender: str | None = Field(default=None, max_length=20)
    date_of_birth: date | None = None
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = None
    classroom_id: int | None = None
    status: str | None = None

    @field_validator("student_code", mode="before")
    @classmethod
    def trim_code(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("student_code cannot be blank")
        return value

    @field_validator("first_name", "last_name", mode="before")
    @classmethod
    def trim_optional_names(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("name cannot be blank")
        return value

    @field_validator("date_of_birth")
    @classmethod
    def reject_future_birth_date(cls, value):
        if value and value > date.today():
            raise ValueError("date_of_birth cannot be in the future")
        return value

    @field_validator("status")
    @classmethod
    def active_or_archived(cls, value):
        if value is not None and value not in {"active", "archived"}:
            raise ValueError("status must be active or archived")
        return value


class StudentStatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def active_or_archived(cls, value):
        if value not in {"active", "archived"}:
            raise ValueError("status must be active or archived")
        return value


class StudentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    student_code: str
    first_name: str
    middle_name: str | None
    last_name: str
    gender: str | None
    date_of_birth: date | None
    email: EmailStr | None
    phone: str | None
    address: str | None
    classroom_id: int | None
    classroom: ClassroomBrief | None = None
    status: str
    created_at: datetime
    updated_at: datetime


class ClassroomChoice(BaseModel):
    id: int
    label: str


class StudentPage(BaseModel):
    items: list[StudentRead]
    total: int
    limit: int
    offset: int
