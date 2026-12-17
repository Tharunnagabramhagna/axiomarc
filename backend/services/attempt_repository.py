"""Repository protocol defining persistence methods to coordinate with database/."""

from dataclasses import dataclass, field
from datetime import datetime
import re
from typing import Literal, Protocol

from backend.services.math_parser import normalize_math_line

AttemptMode = Literal["class", "private"]
AttemptStatus = Literal["draft", "in_progress", "submitted"]
ConfirmationStatus = Literal["awaiting_confirmation", "confirmed"]
Language = Literal["en", "hi"]


@dataclass
class AttemptRecord:
    """Persistence-agnostic attempt record matching database/ expectations."""

    id: str
    owner_id: str
    mode: AttemptMode
    class_id: str | None = None
    assignment_id: str | None = None
    question_id: str | None = None
    extracted_problem_text: str = ""
    extracted_equations: list[str] = field(default_factory=list)
    extracted_lines: list[str] = field(default_factory=list)
    confirmed_problem_text: str = ""
    confirmed_equations: list[str] = field(default_factory=list)
    confirmed_lines: list[str] = field(default_factory=list)
    confirmation_status: ConfirmationStatus = "awaiting_confirmation"
    language: Language = "en"
    status: AttemptStatus = "draft"
    attempt_count: int = 0
    hint_progress: int = 0
    last_checked_lines: list[str] = field(default_factory=list)
    answer_locked: bool = True
    version: int = 1
    expected_version: int | None = None
    bump_version: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None
    submitted_at: datetime | None = None


@dataclass(frozen=True)
class StoredIdempotentCheck:
    """Stored check result keyed by (attempt_id, request_id)."""

    request_id: str
    payload_hash: str
    response_data: dict[str, object]


_FINAL_INCOMPLETE_MARKER = "__STATE__:final_incomplete"
_OPERATOR_SPACE_RE = re.compile(r"\s*([=+\-*/^(),])\s*")


def effective_line_signature(lines: list[str]) -> list[str]:
    """Collapse consecutive repeated conclusions and operator spacing quirks."""
    signature: list[str] = []
    for idx, raw in enumerate(lines, start=1):
        norm = _OPERATOR_SPACE_RE.sub(
            r"\1",
            normalize_math_line(raw, line_number=idx).normalized_text,
        )
        if signature and norm == signature[-1]:
            continue
        signature.append(norm)
    return signature


def is_duplicate_check(
    lines: list[str],
    last_checked_lines: list[str],
    *,
    is_final: bool,
    status_val: str,
) -> bool:
    """Return True when identical working was already checked under the same final/non-final state."""
    prev_final_incomplete = (
        bool(last_checked_lines) and last_checked_lines[0] == _FINAL_INCOMPLETE_MARKER
    )
    prev_lines = last_checked_lines[1:] if prev_final_incomplete else last_checked_lines
    if effective_line_signature(lines) != effective_line_signature(prev_lines):
        return False
    if is_final and status_val == "incomplete":
        return prev_final_incomplete
    return True


def encode_last_checked_lines(
    lines: list[str],
    *,
    is_final: bool,
    status_val: str,
) -> list[str]:
    """Encode state marker so repeated Check-final-answer clicks on identical incomplete work dedupe."""
    if is_final and status_val == "incomplete":
        return [_FINAL_INCOMPLETE_MARKER, *lines]
    return list(lines)


class AttemptRepository(Protocol):
    """Interface that Ram's database/ layer implements for attempt persistence."""

    async def create_attempt(self, record: AttemptRecord) -> AttemptRecord:
        """Persist a new attempt record."""
        ...

    async def get_attempt(self, attempt_id: str) -> AttemptRecord | None:
        """Fetch an attempt by ID, or None if not found."""
        ...

    async def save_attempt(self, record: AttemptRecord) -> AttemptRecord:
        """Persist updates to an existing attempt record."""
        ...

    async def unlock_attempt_if_eligible(
        self, attempt_id: str, owner_id: str, *, hint_ladder_length: int = 3
    ) -> AttemptRecord:
        """Atomically unlock an eligible owned attempt without clobbering concurrent checks."""
        ...

    async def submit_attempt_atomic(
        self, attempt_id: str, owner_id: str
    ) -> AttemptRecord:
        """Atomically mark an owned attempt submitted without clobbering concurrent checks."""
        ...

    async def get_idempotent_check(
        self, attempt_id: str, request_id: str
    ) -> StoredIdempotentCheck | None:
        """Return a stored check result for (attempt_id, request_id), if any."""
        ...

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
        """Transactionally persist attempt updates and StepCheck idempotency record.

        Returns (was_duplicate, stored_or_committed_response_data).
        """
        ...

    async def list_attempts_by_owner(
        self, owner_id: str, mode: AttemptMode
    ) -> list[AttemptRecord]:
        """List attempts owned by owner_id filtered by class or private mode."""
        ...


class InsightsRepository(Protocol):
    """Interface that Ram's database/ layer implements for class misconception analytics."""

    async def get_class_owner(self, class_id: str) -> str | None:
        """Return teacher user_id owning class_id, or None if class does not exist."""
        ...

    async def record_misconception(
        self,
        *,
        class_id: str,
        assignment_id: str | None,
        student_id: str,
        category: str,
    ) -> None:
        """Record a class misconception event (never called for Private Practice)."""
        ...

    async def get_distinct_student_misconception_counts(
        self,
        *,
        class_id: str,
        assignment_id: str | None = None,
    ) -> dict[str, int]:
        """Return {category: distinct_student_count} for class/assignment."""
        ...
