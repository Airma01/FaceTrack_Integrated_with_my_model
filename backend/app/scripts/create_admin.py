"""Interactively create the first administrator account."""
from getpass import getpass
import argparse

from sqlalchemy import select

from app.core.security import hash_password
from app.database import SessionLocal
from app.models import User


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an administrator account.")
    parser.add_argument("--full-name", default="Ermias Abebe")
    parser.add_argument("--username", default="airma")
    parser.add_argument("--email", default="airma@gmail.com")
    args = parser.parse_args()
    full_name = args.full_name.strip()
    username = args.username.strip()
    email = args.email.strip().lower()
    password = getpass("Administrator password (8+ characters): ")
    confirm = getpass("Confirm password: ")
    if not full_name or not username or not email:
        raise SystemExit("Name, username, and email are required.")
    if len(password) < 8:
        raise SystemExit("Password must contain at least 8 characters.")
    if password != confirm:
        raise SystemExit("Passwords do not match.")
    try:
        password_hash = hash_password(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    with SessionLocal.begin() as db:
        exists = db.scalar(select(User.id).where((User.username == username) | (User.email == email)))
        if exists:
            raise SystemExit("That username or email is already in use.")
        db.add(User(full_name=full_name, username=username, email=email,
                    hashed_password=password_hash, role="admin", is_active=True))
    print("Administrator account created.")


if __name__ == "__main__":
    main()
