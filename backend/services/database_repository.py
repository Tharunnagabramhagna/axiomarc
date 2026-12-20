"""SQLAlchemy-backed AttemptRepository and InsightsRepository integrating database/."""

from __future__ import annotations

import asyncio
import hashlib
import json
from uuid import uuid4
import weakref

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, sessionmaker

from backend.core.errors import AppError
from backend.services.attempt_repository import (
    AttemptMode,
    AttemptRecord,
    StoredIdempotentCheck,
    encode_last_checked_lines,
    is_duplicate_check,
)
from database.models import (
    Assignment,
    Attempt,
    Class,
    Membership,
    Question,
    StepCheck,
    utc_now,
)


def _json_dumps(items: list[str]) -> str:
    return json.dumps(items, ensure_ascii=False)


def _json_loads(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    except json.JSONDecodeError:
        pass
    return []


def _resolve_class(db: Session, class_ref: str) -> Class | None:
    cleaned = class_ref.strip()
    if not cleaned:
        return None
    row = db.scalar(select(Class).where(Class.public_id == cleaned))
    if row is not None:
        return row
    if cleaned.isdigit():
        return db.get(Class, int(cleaned))
    return None


def _resolve_assignment(db: Session, assignment_ref: str) -> Assignment | None:
    cleaned = assignment_ref.strip()
    if not cleaned:
        return None
    row = db.scalar(select(Assignment).where(Assignment.public_id == cleaned))
    if row is not None:
        return row
    if cleaned.isdigit():
        return db.get(Assignment, int(cleaned))
    return None


def _resolve_attempt(
    db: Session,
    attempt_ref: str,
    *,
    for_update: bool = False,
    with_relations: bool = False,
) -> Attempt | None:
    cleaned = attempt_ref.strip()
    if not cleaned:
        return None
    use_lock = for_update and db.bind is not None and db.bind.dialect.name != "sqlite"
    opts = (
        (
            joinedload(Attempt.assignment).joinedload(Assignment.classroom),
            joinedload(Attempt.question),
        )
        if with_relations
        else ()
    )
    stmt = select(Attempt).where(Attempt.public_id == cleaned)
    if opts:
        stmt = stmt.options(*opts)
    if use_lock:
        stmt = stmt.with_for_update()
    row = db.scalar(stmt)
    if row is not None:
        return row
    if cleaned.isdigit():
        pk_stmt = select(Attempt).where(Attempt.id == int(cleaned))
        if opts:
            pk_stmt = pk_stmt.options(*opts)
        if use_lock:
            pk_stmt = pk_stmt.with_for_update()
        return db.scalar(pk_stmt)
    return None


def _db_to_record(
    db: Session,
    row: Attempt,
    *,
    assignments_by_id: dict[int, Assignment] | None = None,
    classes_by_id: dict[int, Class] | None = None,
    questions_by_id: dict[int, Question] | None = None,
) -> AttemptRecord:
    mode: AttemptMode = "class" if row.mode == "assignment" else "private"
    class_id: str | None = None
    assignment_id: str | None = None
    question_prompt = row.problem_text or ""

    if row.assignment_id is not None:
        assignment = (
            assignments_by_id.get(row.assignment_id)
            if assignments_by_id is not None
            else db.get(Assignment, row.assignment_id)
        )
        if assignment is not None:
            assignment_id = assignment.public_id or str(assignment.id)
            classroom = (
                classes_by_id.get(assignment.class_id)
                if classes_by_id is not None
                else db.get(Class, assignment.class_id)
            )
            if classroom is not None:
                class_id = classroom.public_id or str(classroom.id)

    if row.question_id is not None and not row.confirmed_problem_text:
        question = (
            questions_by_id.get(row.question_id)
            if questions_by_id is not None
            else db.get(Question, row.question_id)
        )
        if question is not None:
            question_prompt = question.prompt

    if row.status in ("submitted", "completed"):
        api_status = "submitted"
    elif row.confirmation_status == "confirmed" or row.attempt_count > 0:
        api_status = "in_progress"
    else:
        api_status = "draft"

    extracted_problem = row.extracted_problem_text or question_prompt
    confirmed_problem = row.confirmed_problem_text or (
        question_prompt if row.confirmation_status == "confirmed" else ""
    )

    confirmed_lines = _json_loads(row.confirmed_lines_json)
    if not confirmed_lines and row.confirmed_working:
        confirmed_lines = [line for line in row.confirmed_working.splitlines() if line]

    return AttemptRecord(
        id=row.public_id or str(row.id),
        owner_id=str(row.student_id),
        mode=mode,
        class_id=class_id,
        assignment_id=assignment_id,
        question_id=str(row.question_id) if row.question_id is not None else None,
        extracted_problem_text=extracted_problem,
        extracted_equations=_json_loads(row.extracted_equations_json),
        extracted_lines=_json_loads(row.extracted_lines_json),
        confirmed_problem_text=confirmed_problem,
        confirmed_equations=_json_loads(row.confirmed_equations_json),
        confirmed_lines=confirmed_lines,
        confirmation_status=(
            "confirmed"
            if row.confirmation_status == "confirmed"
            else "awaiting_confirmation"
        ),
        language="hi" if row.language == "hi" else "en",
        status=api_status,  # type: ignore[arg-type]
        attempt_count=row.attempt_count,
        hint_progress=row.hint_progress,
        last_checked_lines=_json_loads(row.last_checked_lines_json),
        answer_locked=row.answer_locked,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
        submitted_at=row.submitted_at,
    )


def _apply_record_to_row(row: Attempt, record: AttemptRecord) -> None:
    """Copy updated domain fields from AttemptRecord onto the ORM Attempt row."""
    if row.mode == "private":
        row.problem_text = (
            record.confirmed_problem_text
            or record.extracted_problem_text
            or row.problem_text
            or "Untitled problem"
        )

    if record.status == "submitted":
        row.status = "submitted"
        row.submitted_at = record.submitted_at or utc_now()
    else:
        row.status = "draft"
        row.submitted_at = None

    row.language = record.language
    row.confirmation_status = record.confirmation_status
    row.extracted_problem_text = record.extracted_problem_text
    row.extracted_equations_json = _json_dumps(record.extracted_equations)
    row.extracted_lines_json = _json_dumps(record.extracted_lines)
    row.confirmed_problem_text = record.confirmed_problem_text
    row.confirmed_equations_json = _json_dumps(record.confirmed_equations)
    row.confirmed_lines_json = _json_dumps(record.confirmed_lines)
    row.confirmed_working = "\n".join(record.confirmed_lines)
    row.last_checked_lines_json = _json_dumps(record.last_checked_lines)
    row.attempt_count = record.attempt_count
    row.hint_progress = record.hint_progress
    row.answer_locked = record.answer_locked
    if record.bump_version:
        row.version += 1
    row.updated_at = utc_now()


def _db_request_id(request_id: str) -> str:
    """Fit request_id within StepCheck.request_id VARCHAR(36) deterministically."""
    cleaned = request_id.strip()
    if len(cleaned) <= 36:
        return cleaned
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:36]


def _parse_stored_step_check(row: StepCheck, original_request_id: str) -> StoredIdempotentCheck | None:
    try:
        parsed = json.loads(row.submitted_step)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    payload_hash = parsed.get("payloadHash")
    response_data = parsed.get("response")
    if isinstance(payload_hash, str) and isinstance(response_data, dict):
        return StoredIdempotentCheck(
            request_id=original_request_id,
            payload_hash=payload_hash,
            response_data=response_data,
        )
    return None


class DatabaseAttemptRepository:
    """SQLAlchemy persistence adapter implementing AttemptRepository and InsightsRepository."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._attempt_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = (
            weakref.WeakValueDictionary()
        )

    def _lock_for(self, attempt_id: str) -> asyncio.Lock:
        lock = self._attempt_locks.get(attempt_id)
        if lock is None:
            lock = asyncio.Lock()
            self._attempt_locks[attempt_id] = lock
        return lock

    async def create_attempt(self, record: AttemptRecord) -> AttemptRecord:
        with self._session_factory() as db:
            try:
                student_id = int(record.owner_id)
            except ValueError as exc:
                raise AppError(
                    code="INVALID_USER",
                    message="Authenticated user ID is invalid.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                ) from exc

            if record.mode == "class":
                if not record.assignment_id:
                    raise AppError(
                        code="ASSIGNMENT_REQUIRED",
                        message="Class attempts require an assignmentId.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )
                assignment = _resolve_assignment(db, record.assignment_id)
                if assignment is None:
                    raise AppError(
                        code="ASSIGNMENT_NOT_FOUND",
                        message="Assignment not found.",
                        status_code=status.HTTP_404_NOT_FOUND,
                    )
                if assignment.status != "published":
                    raise AppError(
                        code="FORBIDDEN",
                        message="Assignment is not published yet.",
                        status_code=status.HTTP_403_FORBIDDEN,
                    )
                membership = db.scalar(
                    select(Membership).where(
                        Membership.class_id == assignment.class_id,
                        Membership.student_id == student_id,
                    )
                )
                if membership is None:
                    raise AppError(
                        code="FORBIDDEN",
                        message="You must join this class before starting its assignment.",
                        status_code=status.HTTP_403_FORBIDDEN,
                    )
                question: Question | None = None
                if record.question_id and record.question_id.isdigit():
                    question = db.get(Question, int(record.question_id))
                    if question is not None and question.assignment_id != assignment.id:
                        question = None
                if question is None:
                    question = db.scalar(
                        select(Question)
                        .where(Question.assignment_id == assignment.id)
                        .order_by(Question.id.asc())
                    )
                if question is None:
                    raise AppError(
                        code="QUESTION_NOT_FOUND",
                        message="Assignment has no questions.",
                        status_code=status.HTTP_404_NOT_FOUND,
                    )

                db_row = Attempt(
                    public_id=record.id,
                    student_id=student_id,
                    mode="assignment",
                    assignment_id=assignment.id,
                    question_id=question.id,
                    problem_text=None,
                    status="draft",
                    version=max(record.version, 1),
                    language=record.language,
                    confirmation_status=record.confirmation_status,
                    extracted_problem_text=record.extracted_problem_text or question.prompt,
                    extracted_equations_json=_json_dumps(record.extracted_equations),
                    extracted_lines_json=_json_dumps(record.extracted_lines),
                    confirmed_problem_text=record.confirmed_problem_text,
                    confirmed_equations_json=_json_dumps(record.confirmed_equations),
                    confirmed_lines_json=_json_dumps(record.confirmed_lines),
                    confirmed_working="\n".join(record.confirmed_lines),
                    last_checked_lines_json=_json_dumps(record.last_checked_lines),
                    attempt_count=record.attempt_count,
                    hint_progress=record.hint_progress,
                    answer_locked=record.answer_locked,
                )
            else:
                problem_text = (
                    record.confirmed_problem_text
                    or record.extracted_problem_text
                    or "Untitled problem"
                )
                db_row = Attempt(
                    public_id=record.id,
                    student_id=student_id,
                    mode="private",
                    assignment_id=None,
                    question_id=None,
                    problem_text=problem_text,
                    status="draft",
                    version=max(record.version, 1),
                    language=record.language,
                    confirmation_status=record.confirmation_status,
                    extracted_problem_text=record.extracted_problem_text,
                    extracted_equations_json=_json_dumps(record.extracted_equations),
                    extracted_lines_json=_json_dumps(record.extracted_lines),
                    confirmed_problem_text=record.confirmed_problem_text,
                    confirmed_equations_json=_json_dumps(record.confirmed_equations),
                    confirmed_lines_json=_json_dumps(record.confirmed_lines),
                    confirmed_working="\n".join(record.confirmed_lines),
                    last_checked_lines_json=_json_dumps(record.last_checked_lines),
                    attempt_count=record.attempt_count,
                    hint_progress=record.hint_progress,
                    answer_locked=record.answer_locked,
                )

            db.add(db_row)
            db.commit()
            db.refresh(db_row)
            return _db_to_record(db, db_row)

    async def get_attempt(self, attempt_id: str) -> AttemptRecord | None:
        with self._session_factory() as db:
            row = _resolve_attempt(db, attempt_id, with_relations=True)
            if row is None:
                return None
            assignments_by_id = (
                {row.assignment.id: row.assignment} if row.assignment is not None else {}
            )
            classes_by_id = (
                {row.assignment.classroom.id: row.assignment.classroom}
                if row.assignment is not None and row.assignment.classroom is not None
                else {}
            )
            questions_by_id = (
                {row.question.id: row.question} if row.question is not None else {}
            )
            return _db_to_record(
                db,
                row,
                assignments_by_id=assignments_by_id,
                classes_by_id=classes_by_id,
                questions_by_id=questions_by_id,
            )

    async def save_attempt(self, record: AttemptRecord) -> AttemptRecord:
        async with self._lock_for(record.id):
            with self._session_factory() as db:
                try:
                    if (
                        db.bind is not None
                        and db.bind.dialect.name == "sqlite"
                        and not db.in_transaction()
                    ):
                        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
                    row = _resolve_attempt(db, record.id, for_update=True)
                    if row is None:
                        raise AppError(
                            code="ATTEMPT_NOT_FOUND",
                            message="Attempt not found.",
                            status_code=status.HTTP_404_NOT_FOUND,
                        )
                    if (
                        record.expected_version is not None
                        and row.version != record.expected_version
                    ):
                        raise AppError(
                            code="VERSION_CONFLICT",
                            message="This attempt changed. Reopen it before saving again.",
                            status_code=status.HTTP_409_CONFLICT,
                        )

                    _apply_record_to_row(row, record)

                    db.commit()
                    db.refresh(row)
                    return _db_to_record(db, row)
                except Exception:
                    db.rollback()
                    raise

    def _resolve_owned_for_write(
        self, db: Session, attempt_id: str, owner_id: str
    ) -> Attempt:
        if (
            db.bind is not None
            and db.bind.dialect.name == "sqlite"
            and not db.in_transaction()
        ):
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        row = _resolve_attempt(db, attempt_id, for_update=True)
        if row is None:
            raise AppError(
                code="ATTEMPT_NOT_FOUND",
                message="Attempt not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if str(row.student_id) != owner_id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not have permission to access this attempt.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return row

    async def unlock_attempt_if_eligible(
        self, attempt_id: str, owner_id: str, *, hint_ladder_length: int = 3
    ) -> AttemptRecord:
        async with self._lock_for(attempt_id):
            with self._session_factory() as db:
                try:
                    row = self._resolve_owned_for_write(db, attempt_id, owner_id)
                    if row.status in ("submitted", "completed"):
                        raise AppError(
                            code="ATTEMPT_ALREADY_SUBMITTED",
                            message="Submitted attempts cannot be modified.",
                            status_code=status.HTTP_409_CONFLICT,
                        )
                    if row.confirmation_status != "confirmed":
                        raise AppError(
                            code="CONFIRMATION_REQUIRED",
                            message="Confirm the problem before requesting a reveal.",
                            status_code=status.HTTP_409_CONFLICT,
                        )
                    eligible = (row.attempt_count >= 3) or (
                        row.hint_progress >= hint_ladder_length
                    )
                    if eligible and row.answer_locked:
                        row.answer_locked = False
                        row.updated_at = utc_now()
                        db.commit()
                        db.refresh(row)
                    return _db_to_record(db, row)
                except Exception:
                    db.rollback()
                    raise

    async def submit_attempt_atomic(
        self, attempt_id: str, owner_id: str
    ) -> AttemptRecord:
        async with self._lock_for(attempt_id):
            with self._session_factory() as db:
                try:
                    row = self._resolve_owned_for_write(db, attempt_id, owner_id)
                    if row.status in ("submitted", "completed"):
                        raise AppError(
                            code="ATTEMPT_ALREADY_SUBMITTED",
                            message="Attempt has already been submitted.",
                            status_code=status.HTTP_409_CONFLICT,
                        )
                    now = utc_now()
                    row.status = "submitted"
                    row.submitted_at = now
                    row.updated_at = now
                    row.version += 1
                    db.commit()
                    db.refresh(row)
                    return _db_to_record(db, row)
                except Exception:
                    db.rollback()
                    raise

    async def get_idempotent_check(
        self, attempt_id: str, request_id: str
    ) -> StoredIdempotentCheck | None:
        db_req_id = _db_request_id(request_id)
        with self._session_factory() as db:
            attempt_row = _resolve_attempt(db, attempt_id)
            if attempt_row is None:
                return None
            existing = db.scalar(
                select(StepCheck).where(
                    StepCheck.attempt_id == attempt_row.id,
                    StepCheck.request_id == db_req_id,
                )
            )
            if existing is None:
                return None
            return _parse_stored_step_check(existing, request_id)

    async def commit_check_and_save_attempt(
        self,
        record: AttemptRecord,
        *,
        request_id: str | None,
        payload_hash: str,
        response_data: dict[str, object],
        step_number: int,
        is_correct: bool,
        misconception_category: str | None,
        hint: str | None,
        checked_lines: list[str] | None = None,
        status_val: str | None = None,
        is_final: bool = False,
        hint_ladder_length: int = 3,
    ) -> tuple[bool, dict[str, object] | None]:
        db_req_id = _db_request_id(request_id) if request_id is not None else str(uuid4())
        async with self._lock_for(record.id):
            with self._session_factory() as db:
                try:
                    if (
                        db.bind is not None
                        and db.bind.dialect.name == "sqlite"
                        and not db.in_transaction()
                    ):
                        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
                    row = _resolve_attempt(db, record.id, for_update=True)
                    if row is None:
                        raise AppError(
                            code="ATTEMPT_NOT_FOUND",
                            message="Attempt not found.",
                            status_code=status.HTTP_404_NOT_FOUND,
                        )

                    if request_id is not None:
                        existing = db.scalar(
                            select(StepCheck).where(
                                StepCheck.attempt_id == row.id,
                                StepCheck.request_id == db_req_id,
                            )
                        )
                        if existing is not None:
                            stored = _parse_stored_step_check(existing, request_id)
                            if stored is not None and stored.payload_hash == payload_hash:
                                return True, stored.response_data
                            raise AppError(
                                code="REQUEST_ID_CONFLICT",
                                message="This request_id was already used with a different check payload.",
                                status_code=status.HTTP_409_CONFLICT,
                            )

                    if row.status in ("submitted", "completed"):
                        raise AppError(
                            code="ATTEMPT_ALREADY_SUBMITTED",
                            message="Submitted attempts cannot be modified.",
                            status_code=status.HTTP_409_CONFLICT,
                        )

                    lines_to_store = list(
                        checked_lines if checked_lines is not None else record.confirmed_lines
                    )
                    last_checked = _json_loads(row.last_checked_lines_json)
                    if status_val is not None:
                        is_dup_lines = is_duplicate_check(
                            lines_to_store,
                            last_checked,
                            is_final=is_final,
                            status_val=status_val,
                        )
                        if not is_dup_lines and status_val != "unverified":
                            row.attempt_count += 1
                            if status_val in ("incorrect", "incomplete"):
                                row.hint_progress = min(
                                    row.hint_progress + 1, hint_ladder_length
                                )
                            row.last_checked_lines_json = _json_dumps(
                                encode_last_checked_lines(
                                    lines_to_store,
                                    is_final=is_final,
                                    status_val=status_val,
                                )
                            )
                    else:
                        row.attempt_count = record.attempt_count
                        row.hint_progress = record.hint_progress
                        row.last_checked_lines_json = _json_dumps(list(record.last_checked_lines))

                    row.confirmed_lines_json = _json_dumps(lines_to_store)
                    row.confirmed_working = "\n".join(lines_to_store)
                    row.language = record.language
                    row.updated_at = utc_now()

                    committed_response = dict(response_data)
                    committed_response["attemptCount"] = row.attempt_count
                    committed_response["hintProgress"] = row.hint_progress
                    committed_response["hintLadderCompleted"] = (
                        row.hint_progress >= hint_ladder_length
                    )
                    committed_response["answerLocked"] = row.answer_locked

                    should_insert_step_check = (request_id is not None) or (
                        row.mode == "assignment" and bool(misconception_category)
                    )
                    if should_insert_step_check:
                        stored_payload = json.dumps(
                            {
                                "payloadHash": payload_hash,
                                "response": committed_response,
                                "checkedLines": lines_to_store,
                            },
                            ensure_ascii=False,
                        )
                        step_check = StepCheck(
                            attempt_id=row.id,
                            request_id=db_req_id,
                            step_number=max(step_number, 1),
                            submitted_step=stored_payload,
                            is_correct=is_correct,
                            misconception_category=(
                                misconception_category
                                if row.mode == "assignment" and misconception_category
                                else None
                            ),
                            hint=hint,
                        )
                        db.add(step_check)

                    try:
                        db.commit()
                        return False, committed_response
                    except IntegrityError as exc:
                        db.rollback()
                        if request_id is not None:
                            existing = db.scalar(
                                select(StepCheck).where(
                                    StepCheck.attempt_id == row.id,
                                    StepCheck.request_id == db_req_id,
                                )
                            )
                            if existing is not None:
                                stored = _parse_stored_step_check(existing, request_id)
                                if stored is not None and stored.payload_hash == payload_hash:
                                    return True, stored.response_data
                                raise AppError(
                                    code="REQUEST_ID_CONFLICT",
                                    message="This request_id was already used with a different check payload.",
                                    status_code=status.HTTP_409_CONFLICT,
                                ) from exc
                        raise
                except Exception:
                    db.rollback()
                    raise

    async def list_attempts_by_owner(
        self, owner_id: str, mode: AttemptMode
    ) -> list[AttemptRecord]:
        try:
            student_id = int(owner_id)
        except ValueError:
            return []

        db_mode = "assignment" if mode == "class" else "private"
        with self._session_factory() as db:
            rows = db.scalars(
                select(Attempt)
                .where(
                    Attempt.student_id == student_id,
                    Attempt.mode == db_mode,
                )
                .order_by(Attempt.updated_at.desc(), Attempt.id.desc())
            ).all()
            if not rows:
                return []

            assignment_ids = {
                row.assignment_id for row in rows if row.assignment_id is not None
            }
            question_ids = {
                row.question_id
                for row in rows
                if row.question_id is not None and not row.confirmed_problem_text
            }

            assignments_by_id: dict[int, Assignment] = {}
            classes_by_id: dict[int, Class] = {}
            questions_by_id: dict[int, Question] = {}

            if assignment_ids:
                a_rows = db.scalars(
                    select(Assignment).where(Assignment.id.in_(assignment_ids))
                ).all()
                assignments_by_id = {a.id: a for a in a_rows}
                class_ids = {a.class_id for a in a_rows}
                if class_ids:
                    c_rows = db.scalars(
                        select(Class).where(Class.id.in_(class_ids))
                    ).all()
                    classes_by_id = {c.id: c for c in c_rows}

            if question_ids:
                q_rows = db.scalars(
                    select(Question).where(Question.id.in_(question_ids))
                ).all()
                questions_by_id = {q.id: q for q in q_rows}

            return [
                _db_to_record(
                    db,
                    row,
                    assignments_by_id=assignments_by_id,
                    classes_by_id=classes_by_id,
                    questions_by_id=questions_by_id,
                )
                for row in rows
            ]

    async def get_class_owner(self, class_id: str) -> str | None:
        with self._session_factory() as db:
            classroom = _resolve_class(db, class_id)
            if classroom is None:
                return None
            return str(classroom.teacher_id)

    async def record_misconception(
        self,
        *,
        class_id: str,
        assignment_id: str | None,
        student_id: str,
        category: str,
    ) -> None:
        try:
            student_pk = int(student_id)
        except ValueError:
            return

        with self._session_factory() as db:
            filters = [
                Attempt.student_id == student_pk,
                Attempt.mode == "assignment",
            ]
            if assignment_id:
                assignment = _resolve_assignment(db, assignment_id)
                if assignment is not None:
                    filters.append(Attempt.assignment_id == assignment.id)
            attempt = db.scalar(
                select(Attempt)
                .where(*filters)
                .order_by(Attempt.updated_at.desc(), Attempt.id.desc())
            )
            if attempt is None:
                return
            step_check = StepCheck(
                attempt_id=attempt.id,
                request_id=str(uuid4()),
                step_number=1,
                submitted_step="",
                is_correct=False,
                misconception_category=category,
                hint=None,
            )
            db.add(step_check)
            db.commit()

    async def get_distinct_student_misconception_counts(
        self,
        *,
        class_id: str,
        assignment_id: str | None = None,
    ) -> dict[str, int]:
        from sqlalchemy import func

        with self._session_factory() as db:
            classroom = _resolve_class(db, class_id)
            if classroom is None:
                return {}

            filters = [
                Assignment.class_id == classroom.id,
                Attempt.mode == "assignment",
                StepCheck.misconception_category.is_not(None),
                StepCheck.misconception_category != "",
            ]
            if assignment_id is not None:
                assignment = _resolve_assignment(db, assignment_id)
                if assignment is None or assignment.class_id != classroom.id:
                    return {}
                filters.append(Attempt.assignment_id == assignment.id)

            distinct_students = func.count(func.distinct(Attempt.student_id)).label(
                "affected_student_count"
            )
            rows = db.execute(
                select(
                    StepCheck.misconception_category.label("misconception_category"),
                    distinct_students,
                )
                .select_from(StepCheck)
                .join(Attempt, StepCheck.attempt_id == Attempt.id)
                .join(Assignment, Attempt.assignment_id == Assignment.id)
                .where(*filters)
                .group_by(StepCheck.misconception_category)
                .order_by(StepCheck.misconception_category.asc())
            ).all()
            return {
                row.misconception_category: int(row.affected_student_count)
                for row in rows
            }
