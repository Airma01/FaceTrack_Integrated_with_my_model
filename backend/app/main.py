import logging
import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.database import engine
from app.routes import attendance, auth, classrooms, dashboard, face, reports, student, users
from app.routes import attendance_sessions

settings = get_settings()

# Uvicorn does not show application INFO logs by default.
_app_logger = logging.getLogger("app")
if not _app_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    _app_logger.addHandler(_handler)
    _app_logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())

app = FastAPI(title="FaceTrack Attendance API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(student.router, prefix="/api")
app.include_router(classrooms.router, prefix="/api")
app.include_router(face.router, prefix="/api")
app.include_router(face.detection_router, prefix="/api")
app.include_router(attendance_sessions.router, prefix="/api")
app.include_router(attendance_sessions.classroom_router, prefix="/api")
app.include_router(attendance.router, prefix="/api")
app.include_router(attendance.student_router, prefix="/api")
app.include_router(attendance.session_tools_router, prefix="/api")
app.include_router(reports.router, prefix="/api")


@app.get("/api/health", tags=["health"])
def health():
    return {"status": "ok"}


@app.get("/api/health/database", tags=["health"])
def database_health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database is unavailable") from exc
    return {"status": "ok", "database": "connected"}


@app.get("/", include_in_schema=False)
def root():
    return {"service": "FaceTrack Attendance API", "health": "/api/health"}
