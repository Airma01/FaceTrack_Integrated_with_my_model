from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.core.security import hash_password
from app.database import get_db
from app.models import User
from app.schemas.auth import UserCreate, UserRead, UserStatusUpdate, UserUpdate
from app.services.auth_service import create_user

router = APIRouter(prefix="/users", tags=["users"])
admin_only = Depends(require_roles("admin"))


def commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Username or email is already in use") from exc


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED, dependencies=[admin_only])
def create(payload: UserCreate, db: Session = Depends(get_db)):
    try:
        user = create_user(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    commit_or_conflict(db)
    db.refresh(user)
    return user


@router.get("", response_model=list[UserRead], dependencies=[admin_only])
def list_users(q: str | None = None, limit: int = Query(50, ge=1, le=100),
               offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    query = select(User).order_by(User.full_name, User.id).limit(limit).offset(offset)
    if q:
        term = f"%{q.strip()}%"
        query = query.where(or_(User.full_name.ilike(term), User.username.ilike(term), User.email.ilike(term)))
    return db.scalars(query).all()


@router.get("/{user_id}", response_model=UserRead, dependencies=[admin_only])
def get_user(user_id: int, db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.put("/{user_id}", response_model=UserRead, dependencies=[admin_only])
def update_user(user_id: int, payload: UserUpdate, db: Session = Depends(get_db),
                actor: User = Depends(require_roles("admin"))):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    values = payload.model_dump(exclude_unset=True)
    if actor.id == user.id and values.get("role", "admin") != "admin":
        raise HTTPException(status_code=409, detail="You cannot remove your own administrator role")
    password = values.pop("password", None)
    if "email" in values and values["email"] is not None:
        values["email"] = str(values["email"]).lower()
    for key, value in values.items():
        if key in {"full_name", "username"} and value is not None:
            value = value.strip()
        setattr(user, key, value)
    if password:
        try:
            user.hashed_password = hash_password(password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    commit_or_conflict(db)
    db.refresh(user)
    return user


@router.patch("/{user_id}/status", response_model=UserRead, dependencies=[admin_only])
def set_user_status(user_id: int, payload: UserStatusUpdate, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles("admin"))):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == actor.id and not payload.is_active:
        raise HTTPException(status_code=409, detail="You cannot deactivate your own account")
    user.is_active = payload.is_active
    db.commit()
    db.refresh(user)
    return user
