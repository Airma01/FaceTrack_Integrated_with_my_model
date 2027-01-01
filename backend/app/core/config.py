from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parents[2] / ".env",
                                      env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://localhost:5432/facetrack_attendance"
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=30, gt=0, le=1440)
    cookie_secure: bool = False
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    student_photo_dir: str = "uploads/students"
    max_photo_size_bytes: int = Field(default=5 * 1024 * 1024, gt=0, le=25 * 1024 * 1024)
    face_embedding_encryption_key: str | None = None
    max_face_image_bytes: int = Field(default=5 * 1024 * 1024, gt=0, le=10 * 1024 * 1024)
    inactive_face_retention_days: int = Field(default=90, gt=0, le=3650)
    face_cosine_threshold: float = Field(default=0.50, ge=0, le=1)
    face_detector_backend: Literal["yunet", "keras"] = "yunet"
    face_detection_threshold: float = Field(default=0.5, ge=0.1, le=0.99)
    face_detection_nms_threshold: float = Field(default=0.3, ge=0.1, le=0.9)
    face_detection_max_side: int = Field(default=960, ge=320, le=1920)
    face_min_size: int = Field(default=96, ge=40, le=512)
    face_threshold_validated: bool = False
    attendance_grace_minutes: int = Field(default=10, ge=0, le=180)
    max_attendance_frame_bytes: int = Field(default=2 * 1024 * 1024, gt=0, le=5 * 1024 * 1024)
    recognition_min_interval_ms: int = Field(default=500, ge=0, le=10000)
    low_attendance_threshold: float = Field(default=75, ge=0, le=100)

    @field_validator("jwt_secret_key")
    @classmethod
    def require_strong_configured_secret(cls, value):
        if value is not None and len(value.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 bytes")
        return value

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
