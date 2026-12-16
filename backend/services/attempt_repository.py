"""Repository protocol defining persistence methods to coordinate with database/."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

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
