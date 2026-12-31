"""Encrypt pre-existing plaintext embeddings without deleting or re-encoding them."""
import numpy as np
from sqlalchemy import select

from app.database import SessionLocal
from app.models import FaceEmbedding
from app.services.face_service import decrypt_embedding, encrypt_embedding


def main() -> None:
    with SessionLocal() as db:
        rows = db.scalars(select(FaceEmbedding).order_by(FaceEmbedding.id)).all()
        legacy: list[tuple[FaceEmbedding, np.ndarray]] = []
        for row in rows:
            stored = bytes(row.embedding)
            if stored.startswith(b"gAAAA"):
                # Verify existing Fernet tokens with the configured key before proceeding.
                decrypt_embedding(stored)
                continue
            if len(stored) != 512 * 4:
                raise ValueError("Found a face embedding with an unexpected byte length; no records were changed")
            vector = np.frombuffer(stored, dtype="<f4").copy()
            if not np.isfinite(vector).all():
                raise ValueError("Found a non-finite legacy embedding; no records were changed")
            legacy.append((row, vector))
        print(f"Found {len(rows)} total enrollment(s); {len(legacy)} plaintext embedding(s) need encryption.")
        if not legacy:
            return
        if input("Type ENCRYPT to update the existing embedding bytes in place: ").strip() != "ENCRYPT":
            print("No records were changed.")
            return
        for row, vector in legacy:
            row.embedding = encrypt_embedding(vector)
        db.commit()
        print(f"Encrypted {len(legacy)} existing embedding(s). Enrollment IDs and metadata were retained.")


if __name__ == "__main__":
    main()
