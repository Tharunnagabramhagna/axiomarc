# AxiomArc

**Problem Statement:** PS-4 — The Tutor That Refuses to Give the Answer

AxiomArc is a step-by-step tutoring system that verifies student problem-solving work line by line, identifies the first incorrect step, and guides learners with targeted hints and explanations without prematurely revealing the final answer.

---

## Repository Structure

| Directory | Responsibility |
|---|---|
| `frontend/` | Client UI, step editor, hint/revisit UX, and AxiomArc visual assets |
| `backend/` | API server, symbolic/step verification, attempt tracking, and answer-unlocking rules |
| `database/` | Database schemas, migrations, and data-layer definitions |
| `tests/` | Cross-module integration and end-to-end verification tests |

---

## Branch Ownership & Workflow

| Member | Branch | Primary Scope |
|---|---|---|
| Tharun | `feat/frontend` | `frontend/` |
| Sowjanya | `feat/backend` | `backend/` |
| Ram | `feat/database` | `database/` |
| Surya | `integration/ps4` (temporary) | Root wiring, `tests/`, and final tested merge |

### Creating Your Feature Branch from Updated `main`

Before starting work, update your local `main` and create or update your feature branch from it:

```bash
git fetch origin
git checkout main
git pull --ff-only origin main
git checkout -b feat/<your-branch>
```

If your feature branch already exists (such as `feat/frontend`), rebase or merge the updated `main` into your branch rather than pushing directly to `main`:

```bash
git checkout feat/<your-branch>
git merge main
```

- Work only within your assigned branch and directory scope.
- Do not push directly to `main` or force push.
- Surya integrates verified work from the feature branches on the temporary integration branch and merges into `main` via a pull request.
- Never commit secrets, API keys, seeded credentials, or real student data.

---

## Integrated Application Setup & Running

### 1. Backend & Database Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
alembic upgrade head
```

Copy `backend/.env.example` to `backend/.env` and optionally set `GEMINI_API_KEY` for handwritten photo OCR (`/api/tutor/extract`). Never commit `backend/.env` or real secrets.

### 2. Frontend Build & Development

```powershell
cd frontend
npm ci
npm run build
```

- **Full-stack production server** (serves both `/api/*` and built `frontend/dist/`):

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

- **Frontend dev server with `/api` proxy** (run alongside `uvicorn` on port `8000`):

```powershell
cd frontend
npm run dev
```

### 3. Verification & Test Suites

```powershell
# Database, backend, and cross-module API integration tests
.\.venv\Scripts\python.exe -m pytest database/tests backend/tests tests -v

# Frontend lint, typecheck, build, and Playwright fixture suite
cd frontend
npm run format:check
npm run typecheck
npm run lint
npm run build
npm test

# Live full-stack browser E2E test (FastAPI + SQLite + SymPy + built React UI)
.\frontend\node_modules\.bin\playwright.cmd test --config=tests\e2e\playwright.live.config.ts
```

---

## Implemented API Endpoints

- **Auth & Profile:** `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/me`, `PATCH /api/me` (`HttpOnly` cookie sessions)
- **Classrooms & Assignments:** `GET /api/classes`, `POST /api/classes`, `POST /api/classes/join`, `POST /api/assignments/draft`, `POST /api/assignments/{id}/publish`
- **Tutor & Verification:** `POST /api/tutor/extract`, `POST /api/attempts`, `POST /api/attempts/task`, `GET /api/attempts/{id}`, `PATCH /api/attempts/{id}`, `POST /api/attempts/{id}/confirm`, `POST /api/attempts/{id}/check`, `POST /api/attempts/{id}/reveal`, `POST /api/attempts/{id}/submit`
- **History & Insights:** `GET /api/history?mode=class|private`, `GET /api/classes/{id}/insights`, `GET /api/health`

---

## Database Module (`database/`)

The `database/` module provides the SQLAlchemy ORM schema, Alembic migrations, SQLite/SQLAlchemy session configuration, and data-access query functions.

### Entities (`database/models.py`)

- `User`: Account identity (`email`, `password_hash`, `role` in `teacher` | `student`).
- `Session`: Auth session token storage (`token_hash`, `expires_at`).
- `Class`: Teacher-owned classes with unique `join_code`.
- `Membership`: Unique student-to-class enrollment (`uq_membership_class_student`).
- `Assignment`: Class assignments (`draft` | `published`, `published_at`).
- `Question`: Assignment questions (`prompt`, `answer_key`).
- `Attempt`: Student work in `assignment` or `private` mode (`draft` | `submitted` | `completed`, `confirmed_working`, `hint_progress`, `submitted_at`).
- `StepCheck`: Step-level verification records (`step_number > 0`, `request_id` idempotency per attempt via `uq_step_check_request`, `misconception_category`, `hint`).

### Query Functions (`database/queries.py`)

- **Users:** `get_user_by_id`, `get_user_by_email`, `create_user` (requires pre-hashed `password_hash`).
- **Classes & Memberships:** `create_class`, `get_class_by_join_code`, `add_student_to_class`.
- **Assignments & Questions:** `create_assignment`, `add_question`, `publish_assignment`, `get_published_assignments_for_student` (returns published assignments with question `id`/`prompt` only; `answer_key` is never exposed).
- **Attempts & StepChecks:** `create_assignment_attempt`, `create_private_attempt`, `get_attempt_for_student`, `save_attempt_draft`, `submit_attempt`, `record_step_check`, `get_step_checks_for_attempt`.
- **Teacher Analytics:**
  - `get_class_submitted_student_count(db, teacher_id, class_id)` -> `int`: distinct students with `submitted` or `completed` assignment attempts in the class.
  - `get_assignment_submitted_student_counts(db, teacher_id, class_id)` -> `list[dict]`: all assignments in the class (including `draft` assignments with count `0`), each reporting `assignment_id`, `title`, `status`, and `distinct_student_count` for `submitted`/`completed` attempts.
  - `get_assignment_misconception_summary(db, teacher_id, assignment_id, minimum_group_size)` -> `list[dict]`: aggregates `misconception_category` by distinct affected students across `submitted`/`completed` assignment attempts, excluding `NULL`/empty categories, private attempts, and categories with fewer than `minimum_group_size` affected students (`minimum_group_size` is required and must be a positive integer).

### Boundaries & Locking Limitations

- **Database vs. Backend:** `database/queries.py` enforces role, ownership, membership, draft-state, and privacy boundaries at the data-access layer. Password hashing/verification, session token lifecycle, HTTP authentication, and symbolic step evaluation belong to `backend/`.
- **SQLite Locking:** `save_attempt_draft` and `submit_attempt` use conditional SQL `UPDATE ... WHERE status = 'draft'` statements. `record_step_check` uses `SELECT ... FOR UPDATE` with `populate_existing=True` (row-level locking on PostgreSQL) plus a conditional `UPDATE attempts` write-lock guard on SQLite because SQLite ignores `FOR UPDATE` and uses database-wide `RESERVED` write locks, which serialize concurrent writes on SQLite.
