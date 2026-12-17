"""In-memory AttemptRepository and InsightsRepository used until database/ is integrated."""

import asyncio
from collections import defaultdict
from copy import deepcopy
import weakref

from backend.services.attempt_repository import (
    AttemptMode,
    AttemptRecord,
    StoredIdempotentCheck,
    encode_last_checked_lines,
    is_duplicate_check,
)


class InMemoryAttemptRepository:
    """In-memory store for attempts and class misconception analytics."""

    def __init__(self) -> None:
        self._records: dict[str, AttemptRecord] = {}
        self._class_owners: dict[str, str] = {}
        # (class_id, assignment_id_or_empty, category) -> set of distinct student_ids
        self._misconceptions: dict[tuple[str, str, str], set[str]] = defaultdict(set)
        # (attempt_id, request_id) -> StoredIdempotentCheck
        self._idempotent_checks: dict[tuple[str, str], StoredIdempotentCheck] = {}
        self._attempt_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = (
            weakref.WeakValueDictionary()
        )

    def _lock_for(self, attempt_id: str) -> asyncio.Lock:
        lock = self._attempt_locks.get(attempt_id)
        if lock is None:
            lock = asyncio.Lock()
            self._attempt_locks[attempt_id] = lock
        return lock

    def register_class(self, class_id: str, teacher_id: str) -> None:
        """Register a class owner for testing and standalone backend runs."""
        self._class_owners[class_id] = teacher_id

    async def create_attempt(self, record: AttemptRecord) -> AttemptRecord:
        saved = deepcopy(record)
        saved.expected_version = None
        saved.bump_version = False
        self._records[saved.id] = saved
        return deepcopy(saved)

    async def get_attempt(self, attempt_id: str) -> AttemptRecord | None:
        record = self._records.get(attempt_id)
        return deepcopy(record) if record is not None else None

    def _save_attempt_unlocked(self, record: AttemptRecord) -> AttemptRecord:
        existing = self._records.get(record.id)
        if (
            existing is not None
            and record.expected_version is not None
            and existing.version != record.expected_version
        ):
            from fastapi import status
            from backend.core.errors import AppError

            raise AppError(
                code="VERSION_CONFLICT",
                message="This attempt was modified elsewhere.",
                status_code=status.HTTP_409_CONFLICT,
            )
        saved = deepcopy(record)
        current_ver = existing.version if existing is not None else saved.version
        saved.version = current_ver + 1 if record.bump_version else current_ver
        saved.expected_version = None
        saved.bump_version = False
        self._records[saved.id] = saved
        return deepcopy(saved)

    async def save_attempt(self, record: AttemptRecord) -> AttemptRecord:
        async with self._lock_for(record.id):
            return self._save_attempt_unlocked(record)

    def _get_owned_in_memory(self, attempt_id: str, owner_id: str) -> AttemptRecord:
        from fastapi import status
        from backend.core.errors import AppError

        existing = self._records.get(attempt_id)
        if existing is None:
            raise AppError(
                code="ATTEMPT_NOT_FOUND",
                message="Attempt not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if existing.owner_id != owner_id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not have permission to access this attempt.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return existing

    async def unlock_attempt_if_eligible(
        self, attempt_id: str, owner_id: str, *, hint_ladder_length: int = 3
    ) -> AttemptRecord:
        from datetime import datetime, timezone
        from fastapi import status
        from backend.core.errors import AppError

        async with self._lock_for(attempt_id):
            existing = self._get_owned_in_memory(attempt_id, owner_id)
            if existing.status == "submitted":
                raise AppError(
                    code="ATTEMPT_ALREADY_SUBMITTED",
                    message="Submitted attempts cannot be modified.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            if existing.confirmation_status != "confirmed":
                raise AppError(
                    code="CONFIRMATION_REQUIRED",
                    message="Confirm the problem before requesting a reveal.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            if (
                existing.attempt_count >= 3 or existing.hint_progress >= hint_ladder_length
            ) and existing.answer_locked:
                existing.answer_locked = False
                existing.updated_at = datetime.now(timezone.utc)
            return deepcopy(existing)

    async def submit_attempt_atomic(
        self, attempt_id: str, owner_id: str
    ) -> AttemptRecord:
        from datetime import datetime, timezone
        from fastapi import status
        from backend.core.errors import AppError

        async with self._lock_for(attempt_id):
            existing = self._get_owned_in_memory(attempt_id, owner_id)
            if existing.status == "submitted":
                raise AppError(
                    code="ATTEMPT_ALREADY_SUBMITTED",
                    message="Attempt has already been submitted.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            now = datetime.now(timezone.utc)
            existing.status = "submitted"
            existing.submitted_at = now
            existing.updated_at = now
            existing.version += 1
            return deepcopy(existing)

    async def get_idempotent_check(
        self, attempt_id: str, request_id: str
    ) -> StoredIdempotentCheck | None:
        return self._idempotent_checks.get((attempt_id, request_id))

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
        _ = (step_number, is_correct, hint)
        async with self._lock_for(record.id):
            if request_id is not None:
                existing = self._idempotent_checks.get((record.id, request_id))
                if existing is not None:
                    if existing.payload_hash == payload_hash:
                        return True, deepcopy(existing.response_data)
                    from fastapi import status
                    from backend.core.errors import AppError

                    raise AppError(
                        code="REQUEST_ID_CONFLICT",
                        message="This request_id was already used with a different check payload.",
                        status_code=status.HTTP_409_CONFLICT,
                    )

            fresh = deepcopy(self._records.get(record.id) or record)
            if fresh.status == "submitted":
                from fastapi import status
                from backend.core.errors import AppError

                raise AppError(
                    code="ATTEMPT_ALREADY_SUBMITTED",
                    message="Submitted attempts cannot be modified.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            lines_to_store = list(checked_lines if checked_lines is not None else record.confirmed_lines)
            fresh.confirmed_lines = lines_to_store
            fresh.language = record.language
            fresh.updated_at = record.updated_at
            if fresh.status == "draft":
                fresh.status = "in_progress"

            if status_val is not None:
                is_dup_lines = is_duplicate_check(
                    lines_to_store,
                    fresh.last_checked_lines,
                    is_final=is_final,
                    status_val=status_val,
                )
                if not is_dup_lines and status_val != "unverified":
                    fresh.attempt_count += 1
                    if status_val in ("incorrect", "incomplete"):
                        fresh.hint_progress = min(fresh.hint_progress + 1, hint_ladder_length)
                    fresh.last_checked_lines = encode_last_checked_lines(
                        lines_to_store,
                        is_final=is_final,
                        status_val=status_val,
                    )
            else:
                fresh.attempt_count = record.attempt_count
                fresh.hint_progress = record.hint_progress
                fresh.last_checked_lines = list(record.last_checked_lines)

            committed_response = deepcopy(response_data)
            committed_response["attemptCount"] = fresh.attempt_count
            committed_response["hintProgress"] = fresh.hint_progress
            committed_response["hintLadderCompleted"] = fresh.hint_progress >= hint_ladder_length
            committed_response["answerLocked"] = fresh.answer_locked

            self._save_attempt_unlocked(fresh)
            if request_id is not None:
                self._idempotent_checks[(record.id, request_id)] = StoredIdempotentCheck(
                    request_id=request_id,
                    payload_hash=payload_hash,
                    response_data=deepcopy(committed_response),
                )
            if fresh.mode == "class" and fresh.class_id and misconception_category:
                await self.record_misconception(
                    class_id=fresh.class_id,
                    assignment_id=fresh.assignment_id,
                    student_id=fresh.owner_id,
                    category=misconception_category,
                )
            return False, committed_response

    async def list_attempts_by_owner(
        self, owner_id: str, mode: AttemptMode
    ) -> list[AttemptRecord]:
        matches = [
            deepcopy(rec)
            for rec in self._records.values()
            if rec.owner_id == owner_id and rec.mode == mode
        ]
        matches.sort(
            key=lambda rec: rec.updated_at or rec.created_at or 0,  # type: ignore[arg-type]
            reverse=True,
        )
        return matches

    async def get_class_owner(self, class_id: str) -> str | None:
        return self._class_owners.get(class_id)

    async def record_misconception(
        self,
        *,
        class_id: str,
        assignment_id: str | None,
        student_id: str,
        category: str,
    ) -> None:
        key = (class_id, assignment_id or "", category)
        self._misconceptions[key].add(student_id)

    async def get_distinct_student_misconception_counts(
        self,
        *,
        class_id: str,
        assignment_id: str | None = None,
    ) -> dict[str, int]:
        counts: dict[str, set[str]] = defaultdict(set)
        for (cid, aid, category), students in self._misconceptions.items():
            if cid != class_id:
                continue
            if assignment_id is not None and aid != assignment_id:
                continue
            counts[category].update(students)
        return {cat: len(students) for cat, students in sorted(counts.items())}
