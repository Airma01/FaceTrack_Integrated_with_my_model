from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LoginRequest(BaseModel):
    username: str
    password: str


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    username: str
    email: EmailStr
    role: str
    is_active: bool


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=150)
    username: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    role: str = "teacher"

    @field_validator("role")
    @classmethod
    def supported_role(cls, value):
        if value not in {"admin", "teacher", "operator"}:
            raise ValueError("role must be admin, teacher, or operator")
        return value


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    username: str | None = Field(default=None, min_length=1, max_length=100)
    email: EmailStr | None = None
    role: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=72)

    @field_validator("role")
    @classmethod
    def supported_role(cls, value):
        if value is not None and value not in {"admin", "teacher", "operator"}:
            raise ValueError("role must be admin, teacher, or operator")
        return value


class UserStatusUpdate(BaseModel):
    is_active: bool
