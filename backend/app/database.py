"""Database engine and request-scoped SQLAlchemy sessions."""
import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker
from dotenv import load_dotenv

from app.models import Base

load_dotenv()


def _database_url() -> str | URL:
    value = os.getenv("DATABASE_URL", "postgresql+psycopg://localhost:5432/facetrack_attendance")
    parsed = make_url(value)
    if parsed.get_backend_name() != "postgresql":
        raise ValueError("DATABASE_URL must use PostgreSQL")
    # Accept common PostgreSQL URL forms while consistently using psycopg 3.
    if parsed.drivername in {"postgresql", "postgresql+psycopg2"}:
        parsed = parsed.set(drivername="postgresql+psycopg")
    return parsed


def _make_engine(url: str | URL):
    parsed = make_url(url) if isinstance(url, str) else url
    kwargs: dict = {
        "pool_pre_ping": True,
        "pool_size": 5,
        "max_overflow": 10,
        "pool_timeout": 30,
        "pool_recycle": 1800,
    }
    return create_engine(parsed, **kwargs)


engine = _make_engine(_database_url())
SessionLocal = sessionmaker(bind=engine, class_=Session, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield one session per request and always close it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
