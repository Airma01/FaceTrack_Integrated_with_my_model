from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import User
from app.schemas.auth import UserCreate


def authenticate(db: Session, identifier: str, password: str) -> User | None:
    user = db.scalar(select(User).where(or_(User.username == identifier, func.lower(User.email) == identifier.lower())))
    if user is None or not user.is_active or not verify_password(password, user.hashed_password):
        return None
    return user


def create_user(db: Session, payload: UserCreate) -> User:
    user = User(full_name=payload.full_name.strip(), username=payload.username.strip(),
                email=str(payload.email).lower(), hashed_password=hash_password(payload.password), role=payload.role)
    db.add(user)
    return user
