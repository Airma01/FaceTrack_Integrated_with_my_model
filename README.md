# FaceTrack Attendance Suite

FaceTrack is a school attendance management workspace built with FastAPI, SQLAlchemy 2.0, PostgreSQL, Alembic, React, and Vite. It includes authentication, student and classroom management, biometric face enrollment, attendance sessions, live face-recognition attendance, manual attendance, and reports.

## Backend

The database layer uses the `students`, `face_embeddings`, `users`, `classrooms`, `attendance_sessions`, `attendance`, and `attendance_audit_logs` tables. Migrations are managed with Alembic; do not use `Base.metadata.create_all()` to update the application database. Attendance history is protected by restrictive foreign keys, user references use `SET NULL`, and face embeddings are not included in API schemas.

### Configure and run

From the repository root:

```bash
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set these values in `backend/.env`:

- `DATABASE_URL`: PostgreSQL Psycopg 3 URL for `facetrack_attendance`.
- `JWT_SECRET_KEY`: a unique random secret of at least 32 bytes.
- `CORS_ORIGINS`: comma-separated frontend origins.
- `COOKIE_SECURE`: set `true` when serving the app over HTTPS.
- `STUDENT_PHOTO_DIR` and `MAX_PHOTO_SIZE_BYTES`: photo storage settings.
- `TEST_DATABASE_URL`: optional, separate PostgreSQL test database ending in `_test`.
- `FACE_EMBEDDING_ENCRYPTION_KEY`: required for enrollment. Generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`, then keep it outside source control and database backups.
- `INACTIVE_FACE_RETENTION_DAYS`: inactive enrollment retention window (default 90 days).
- `FACE_COSINE_THRESHOLD`: configurable cosine similarity threshold (default 0.50).
- `FACE_DETECTOR_BACKEND`: `yunet` by default; set to `keras` only to roll back to the retained prior detector (requires a server restart).
- `FACE_DETECTION_THRESHOLD`, `FACE_DETECTION_NMS_THRESHOLD`, and `FACE_DETECTION_MAX_SIDE`: YuNet score/NMS thresholds and CPU input-size bound.
- `FACE_THRESHOLD_VALIDATED`: remains `false` until the threshold is evaluated on a representative genuine/impostor validation set.
- `ATTENDANCE_GRACE_MINUTES`, `MAX_ATTENDANCE_FRAME_BYTES`, and `RECOGNITION_MIN_INTERVAL_MS`: attendance timing, upload size, and per-user frame rate controls.
- `LOW_ATTENDANCE_THRESHOLD`: default report threshold (75 percent).

Apply migrations and create the first administrator interactively:

```bash
alembic upgrade head
python -m app.scripts.create_admin
```

The bootstrap prompts for the password and defaults to username `admin` and email `admin@facetrack.example`. It never stores or prints the password in plain text.

Start the API from `backend/`:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The health endpoints are `GET /api/health` and `GET /api/health/database`.

### Implemented API

- Auth: `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout`.
- Admin users: `POST /api/users`, `GET /api/users`, `GET /api/users/{id}`, `PUT /api/users/{id}`, and `PATCH /api/users/{id}/status`.
- Dashboard: `GET /api/dashboard/summary` reads active students, classrooms, active users, and attendance for today from PostgreSQL.
- Students: create/list/detail/update/archive, search, and private photo upload/retrieval under `/api/students`.
- Classroom choices: `GET /api/classrooms/choices` supports student assignment without adding classroom management.
- Classrooms: create/list/detail/update/status, teacher assignment, and paginated roster endpoints under `/api/classrooms`.
- Face enrollment: camera or uploaded image enrollment, active status, metadata listing, and soft deactivation under `/api/students/{id}`. Raw embeddings are never returned.
- Attendance sessions: create/list/detail/update, start/complete/cancel transitions, classroom session listing, and recorded attendance summary under `/api/attendance-sessions` and `/api/classrooms/{id}/attendance-sessions`.
- Live attendance: `POST /api/attendance-sessions/{id}/recognize`, `/live-results`, `/attendance`, and `/recognition-statistics`. Frames are validated, processed in memory, and not stored. Models load lazily once. Attendance writes use PostgreSQL `ON CONFLICT DO NOTHING` against the student/session unique constraint.
- Manual attendance: `/api/attendance` listing, manual create, detail, status update, and audit history; student attendance history; completed-session unmarked review and explicit finalization. Finalization only marks unmarked active students absent after confirmation.
- Reports: overview, daily, monthly, classroom, student, trend and low-attendance endpoints plus CSV and PDF exports. Only finalized sessions contribute to reports. Attendance rate is `(present + late) / (finalized session slots - excused records) * 100`.

Authentication uses short-lived JWTs in an HttpOnly SameSite=Lax cookie, or an Authorization Bearer token for API clients. Passwords are bcrypt hashes. Admins can manage classrooms and enrollments; teachers can view their assigned classrooms and students and manage those classroom sessions; operators have read-only classroom, student, and session access. No endpoint returns face embedding data.

Student photos accept validated JPEG/PNG files up to the configured size. Images are checked and re-encoded under generated names in `backend/uploads/students`; filesystem paths are not returned by the API.

Face enrollment and live attendance use OpenCV YuNet from `backend/app/ai/models/face_detection.onnx` and retain the MobileFaceNet checkpoint at `backend/app/ai/best_model.pt`. The repository also contains `backend/app/ai/face_det.onnx`; both files have the same SHA-256. The current filename is generic; the identical artifact previously existed under a `2023mar` filename, so the project does not label it a 2024 release. YuNet runs on OpenCV's CPU backend, downsizes only frames whose longest side exceeds the configured maximum, and returns up to four confidence-ranked faces with five landmarks mapped to original image pixels. Enrollment and live recognition pass through the same landmark alignment, quality checks, RGB conversion, `(pixel - 127.5) / 127.5` normalization, original-plus-horizontal-flip embedding batch, and normalized 512-value MobileFaceNet output. The recognition model is unchanged. Models are loaded once from paths derived from their module locations. Enrollment validates image format, size, single-face count, face dimensions, landmark validity, crop quality, embedding length and finite values. It requires explicit consent and records the consenting authenticated user and timestamp. Existing records receive no fabricated consent timestamp; `consented_at` stays null for legacy rows without consent history.

Embeddings created with an older preprocessing/model version are retained but excluded from matching. Re-enroll each student through the existing Face Enrollment page after changing the pipeline; this adds a current encrypted embedding and deactivates previous active rows of that same version while retaining other-version rows for rollback. Students without a current YuNet-aligned embedding are reported as having no compatible enrollment; they are never matched against legacy vectors. To roll back detection temporarily, set `FACE_DETECTOR_BACKEND=keras` and restart the API. The prior Keras model file and detector implementation remain in place, and that backend uses its original `v8` embedding version so its square-crop vectors are never mixed with YuNet-aligned embeddings. Keep `FACE_THRESHOLD_VALIDATED=false` until a representative set of genuine and different-person photos has been evaluated with `python -m app.scripts.evaluate_threshold <photo-folder>` from `backend/`. The folder should contain one subfolder per person and at least two usable photos per person across at least two people. The command reports pair counts, genuine/different similarity summaries, false rejection rate and false acceptance rate at 0.37, 0.40 and 0.50.

Recognition uses the existing recognizer's L2-normalized 512-dimensional embeddings and dot product (cosine similarity). The active preprocessing contract is `yunet-2023mar+best_model-mbf+five-point-aligned-rgb112-flip-v9`; it is shared by enrollment and live attendance, while YuNet confidence and match similarity are logged without logging embeddings. The detector returns a slightly expanded display box while alignment uses the original image and five landmarks. The default recognition threshold remains 0.50 and is explicitly unvalidated: this repository has no representative genuine/impostor validation dataset, so no false acceptance or false rejection rate or production accuracy is claimed. Tune `FACE_COSINE_THRESHOLD` with approved local validation data before relying on automatic attendance decisions. Only active compatible enrollments for active students in the session classroom are compared. Automatic attendance becomes present/late using the session start time and configured grace period.

Audit changes to manual attendance keep the original record and append the authenticated actor, old/new status and recognition method, timestamp, and reason. Face consent and embedding deletion are distinct: inactive embeddings are ignored immediately; the documented retention command purges them only after the configured retention period and explicit confirmation. Schools must obtain and retain appropriate consent and follow applicable biometric privacy rules.

Embedding bytes are Fernet encrypted before PostgreSQL storage. Keep the encryption key separate from the database and back it up securely; losing it makes active embeddings unusable, and rotating it requires re-encrypting stored values. If the existing database already contains plaintext embeddings, run `python -m app.scripts.encrypt_legacy_face_embeddings` once after configuring the key; it validates records and updates only the bytes after an explicit `ENCRYPT` confirmation. Deactivation immediately excludes an enrollment from use while retaining its encrypted record. The configured 90-day default is applied by the interactive command `python -m app.scripts.purge_inactive_face_embeddings`, which permanently removes inactive embeddings past the window only after an explicit `PURGE` confirmation. Raw camera captures are processed in memory and discarded.

### Tests

```bash
python -m unittest discover -s tests -v
```

Health, route registration, password, and token tests run without PostgreSQL. Database/API integration tests require `TEST_DATABASE_URL` pointing to a dedicated PostgreSQL database ending in `_test`; they create and remove the schema tables in that database. Never point this setting at the application or production database.

## Frontend

Set `VITE_API_BASE_URL` in `frontend/.env` (the example is `http://localhost:8000/api`). From the repository root:

```bash
cd frontend
npm install
npm run dev
```

The frontend includes login, protected role-aware routes, dashboard, student management, classroom list/forms/details/teacher assignment, camera face enrollment, attendance session controls, live camera attendance, manual attendance and audit detail, and daily/monthly/student/classroom/low-attendance reports with SVG charts and CSV/PDF export. User management and settings remain placeholders.

Build and lint:

```bash
npm run build
npm run lint
```
