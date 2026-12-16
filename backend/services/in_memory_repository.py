"""In-memory AttemptRepository and InsightsRepository used until database/ is integrated."""

from collections import defaultdict
from copy import deepcopy

from backend.services.attempt_repository import AttemptMode, AttemptRecord


class InMemoryAttemptRepository:
    """In-memory store for attempts and class misconception analytics."""

    def __init__(self) -> None:
        self._records: dict[str, AttemptRecord] = {}
        self._class_owners: dict[str, str] = {}
        # (class_id, assignment_id_or_empty, category) -> set of distinct student_ids
        self._misconceptions: dict[tuple[str, str, str], set[str]] = defaultdict(set)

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

    async def save_attempt(self, record: AttemptRecord) -> AttemptRecord:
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
