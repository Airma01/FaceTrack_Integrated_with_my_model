"""Interactively purge inactive face embeddings past the configured retention window."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select

from app.core.config import get_settings
from app.database import SessionLocal
from app.models import FaceEmbedding


def main() -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(days=get_settings().inactive_face_retention_days)
    with SessionLocal() as db:
        query = select(func.count(FaceEmbedding.id)).where(
            FaceEmbedding.is_active.is_(False), FaceEmbedding.deactivated_at.is_not(None),
            FaceEmbedding.deactivated_at < cutoff,
        )
        count = db.scalar(query) or 0
        if not count:
            print("No inactive face enrollments are past the configured retention window.")
            return
        print(f"{count} inactive face enrollment(s) are past the configured {get_settings().inactive_face_retention_days}-day retention window.")
        if input("Type PURGE to permanently remove their encrypted embeddings: ").strip() != "PURGE":
            print("No records were removed.")
            return
        result = db.execute(delete(FaceEmbedding).where(
            FaceEmbedding.is_active.is_(False), FaceEmbedding.deactivated_at.is_not(None),
            FaceEmbedding.deactivated_at < cutoff,
        ))
        db.commit()
        print(f"Purged {result.rowcount or 0} inactive face enrollment(s).")


if __name__ == "__main__":
    main()
