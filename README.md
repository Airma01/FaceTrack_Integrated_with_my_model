# FaceTrack PostgreSQL database

The backend uses SQLAlchemy 2.0 with PostgreSQL as its primary database and Psycopg 3 as its driver. Alembic owns schema changes. The AI modules remain independent; face embeddings are stored as opaque PostgreSQL `BYTEA` values through SQLAlchemy `LargeBinary` and should only be returned by explicitly authorized biometric workflows.

## Tables and relationships

- `students`: student identity and optional classroom assignment. Archive students by changing status; attendance foreign keys prevent deleting historical students.
- `face_embeddings`: multiple versioned binary embeddings can belong to one student. The current recognizer returns a 512-dimensional float vector; serialize that real result to bytes at the integration boundary.
- `users`: account identity, password hash, role, and active state. Store only values produced by a password hashing function.
- `classrooms`: class, section, academic year, and optional teacher. The class/section/year tuple is unique.
- `attendance_sessions`: class sessions with scheduled/active/completed/cancelled status and start/end validation.
- `attendance`: one record per student/session, with constrained status, optional method and confidence, and optional recorder.

Relationships connect classrooms to students and sessions, users to managed classrooms and recorded work, students to embeddings and attendance, and sessions to attendance. Foreign keys use restrictive or `SET NULL` behavior for historical records. Attendance creation verifies the student's classroom matches the session. Unique and check constraints enforce duplicate prevention and valid statuses/confidence values.

## PostgreSQL setup

Install dependencies from `backend/`:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set `DATABASE_URL` in `backend/.env` to your PostgreSQL connection string:

```text
postgresql+psycopg://username:password@localhost:5432/facetrack_attendance
```

Create the PostgreSQL database and provide a role with the required schema privileges before running migrations. `.env` files are ignored by Git. Do not commit credentials.

## Migrations

From `backend/`, Alembic reads `DATABASE_URL`:

```bash
alembic upgrade head
alembic revision --autogenerate -m "describe schema change"
alembic upgrade head
```

The initial migration creates all six tables and their constraints and indexes. Use Alembic for application schema management.

## PostgreSQL tests

Create a separate database whose name ends in `_test`, then set `TEST_DATABASE_URL` to that database. The test suite checks the suffix and PostgreSQL dialect before creating and dropping test tables.

```text
TEST_DATABASE_URL=postgresql+psycopg://username:password@localhost:5432/facetrack_attendance_test
```

Run:

```bash
cd backend
python -m unittest discover -s tests -v
```

The suite does not generate or insert fake face embeddings. Its embedding coverage checks that the PostgreSQL schema has the expected binary column.
