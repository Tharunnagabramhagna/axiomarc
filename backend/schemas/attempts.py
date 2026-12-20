"""Schemas for attempt lifecycle, confirmation, step checking, reveal gating, and submission."""

from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator

from backend.schemas.common import Language

AttemptMode = Literal["class", "private"]
AttemptStatus = Literal["draft", "in_progress", "submitted"]
ConfirmationStatus = Literal["awaiting_confirmation", "confirmed"]
CheckStatus = Literal["correct", "incorrect", "incomplete", "unverified"]
CheckOutcome = Literal[
    "valid_so_far",
    "first_incorrect_line",
    "incomplete_solution",
    "complete_and_correct",
    "unverified",
]
VerificationMethod = Literal["symbolic", "unverified"]


class AttemptCreateRequest(BaseModel):
    """Start a new class or private practice attempt."""

    id: str | None = Field(default=None, min_length=1, max_length=64)
    mode: AttemptMode = "private"
    classId: str | None = None
    assignmentId: str | None = None
    questionId: str | None = None
    problemText: str = Field(default="", max_length=4000)
    equations: list[str] = Field(default_factory=list, max_length=50)
    lines: list[str] = Field(default_factory=list, max_length=50)
    language: Language = "en"
    fromExtraction: bool = False


class AttemptUpdateRequest(BaseModel):
    """Save draft working or language preference for an existing attempt."""

    problemText: str | None = Field(default=None, max_length=4000)
    equations: list[str] | None = Field(default=None, max_length=50)
    lines: list[str] | None = Field(default=None, max_length=50)
    language: Language | None = None
    expectedVersion: int | None = Field(default=None, ge=0)


class AttemptConfirmRequest(BaseModel):
    """Confirm or correct extracted problem statement, equations, and working."""

    problemText: str = Field(..., min_length=1, max_length=4000)
    equations: list[str] = Field(default_factory=list, max_length=50)
    lines: list[str] = Field(default_factory=list, max_length=50)
    language: Language | None = None

    @field_validator("problemText")
    @classmethod
    def _strip_problem_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Confirmed problemText must not be empty.")
        return cleaned

    @field_validator("equations", "lines")
    @classmethod
    def _clean_lines(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item.strip()]


class AttemptSummary(BaseModel):
    """Attempt state returned on create, update, confirm, resume, and history listing."""

    id: str
    ownerId: str
    mode: AttemptMode
    classId: str | None = None
    assignmentId: str | None = None
    questionId: str | None = None
    problemText: str = ""
    equations: list[str] = Field(default_factory=list)
    lines: list[str] = Field(default_factory=list)
    extractedProblemText: str = ""
    extractedEquations: list[str] = Field(default_factory=list)
    extractedLines: list[str] = Field(default_factory=list)
    confirmationStatus: ConfirmationStatus = "awaiting_confirmation"
    isConfirmed: bool = False
    language: Language = "en"
    status: AttemptStatus = "draft"
    attemptCount: int = Field(default=0, ge=0)
    hintProgress: int = Field(default=0, ge=0)
    answerLocked: bool = True
    version: int = Field(default=1, ge=1)
    createdAt: datetime | None = None
    updatedAt: datetime | None = None
    submittedAt: datetime | None = None


class AttemptCheckRequest(BaseModel):
    """Confirmed numbered working lines submitted for symbolic verification."""

    request_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        validation_alias=AliasChoices("request_id", "requestId"),
    )
    lines: list[str] = Field(..., min_length=1, max_length=50)
    language: Language = "en"
    isFinal: bool = False

    @field_validator("request_id", mode="before")
    @classmethod
    def _clean_request_id(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("request_id must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("request_id must not be blank.")
        return cleaned

    @field_validator("lines")
    @classmethod
    def _validate_non_empty_lines(cls, value: list[str]) -> list[str]:
        cleaned = [line.strip() for line in value]
        if any(not line for line in cleaned):
            raise ValueError("Each step line must be a non-empty string.")
        return cleaned


class AttemptCheckResponse(BaseModel):
    """Step verification result preserving the agreed PS-4 contract."""

    status: CheckStatus
    outcome: CheckOutcome = "valid_so_far"
    outcomeLabel: str | None = None
    firstWrongLine: int | None = Field(default=None, ge=1)
    category: str | None = None
    categoryLabel: str | None = None
    hint: str | None = None
    answerLocked: bool = True
    explanation: str | None = None
    nextAction: str | None = None
    domain: str = "real"
    verification: VerificationMethod = "symbolic"
    statusLabel: str | None = None
    verificationLabel: str | None = None
    language: Language = "en"
    attemptCount: int = Field(default=1, ge=0)
    hintProgress: int = Field(default=1, ge=0)
    hintLevel: int = Field(default=0, ge=0)
    hintLadderCompleted: bool = False
    provenance: str | None = None
    stepVerdicts: list[dict[str, object]] = Field(default_factory=list)


class AttemptRevealResponse(BaseModel):
    """Explicit server-gated reveal response (never returned inside locked hints)."""

    attemptId: str
    answerLocked: bool
    finalAnswer: str | None = None
    reason: str | None = None


class AttemptSubmitResponse(BaseModel):
    """Response after finalizing an attempt submission."""

    attemptId: str
    status: AttemptStatus = "submitted"
    submittedAt: datetime
    version: int = Field(default=1, ge=1)
