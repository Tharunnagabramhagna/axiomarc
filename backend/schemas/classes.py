"""Schemas for classrooms, capacities, join codes, rosters, assignments, and task-linked attempts."""

from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator, model_validator

SUPPORTED_CLASS_CAPACITIES = (100, 200, 300, 400, 500, 600, 700, 800, 900, 1000)
EnrollmentStatus = Literal["open", "paused", "full"]


def _validate_capacity_value(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("Classroom capacity must be an integer multiple of 100 between 100 and 1000.")
    if value not in SUPPORTED_CLASS_CAPACITIES:
        raise ValueError("Classroom capacity must be one of 100, 200, 300, 400, 500, 600, 700, 800, 900, or 1000.")
    return value


class ClassroomItem(BaseModel):
    """Classroom metadata visible to teachers (with code/capacity) or enrolled students."""

    id: str
    name: str
    code: str | None = None
    maxStudents: int = 100
    studentCount: int | None = None
    remainingSeats: int | None = None
    enrollmentOpen: bool = True
    enrollmentStatus: EnrollmentStatus = "open"


class AssignmentItem(BaseModel):
    """Assignment summary with ordered question prompts (never exposes answer_key)."""

    id: str
    classId: str
    title: str
    questions: list[str]
    published: bool
    version: int = Field(..., ge=1)


class SchoolSnapshotResponse(BaseModel):
    """Classroom and assignment listing scoped to the current actor."""

    rooms: list[ClassroomItem] = Field(default_factory=list)
    assignments: list[AssignmentItem] = Field(default_factory=list)


class CreateClassRequest(BaseModel):
    """Teacher request to create a classroom with configurable capacity and retry idempotency."""

    name: str = Field(..., min_length=1, max_length=150)
    maxStudents: int = Field(default=100)
    enrollmentOpen: bool = True
    requestId: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        validation_alias=AliasChoices("requestId", "request_id"),
    )

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Class name must not be empty.")
        return cleaned

    @field_validator("maxStudents", mode="before")
    @classmethod
    def _validate_max_students(cls, value: object) -> int:
        if value is None:
            raise ValueError("Classroom capacity must not be null.")
        return _validate_capacity_value(value)

    @field_validator("requestId", mode="before")
    @classmethod
    def _clean_request_id(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("requestId must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("requestId must not be blank.")
        return cleaned


class UpdateClassRequest(BaseModel):
    """Teacher request to update classroom capacity or pause/reopen enrollment."""

    maxStudents: int | None = None
    enrollmentOpen: bool | None = None

    @field_validator("maxStudents", mode="before")
    @classmethod
    def _validate_max_students(cls, value: object) -> int | None:
        if value is None:
            return None
        return _validate_capacity_value(value)

    @model_validator(mode="after")
    def _require_any_change(self) -> "UpdateClassRequest":
        if self.maxStudents is None and self.enrollmentOpen is None:
            raise ValueError("Provide maxStudents and/or enrollmentOpen.")
        return self


class RegenerateCodeRequest(BaseModel):
    """Explicitly confirmed teacher request to rotate a classroom join code."""

    confirm: bool = False


class ClassRosterStudent(BaseModel):
    """Safe enrolled student entry for the teacher roster (never includes secrets)."""

    id: str
    name: str
    email: str
    joinedAt: datetime | None = None


class ClassRosterResponse(BaseModel):
    """Paginated classroom enrollment roster for authorized classroom owners."""

    classId: str
    name: str
    code: str
    maxStudents: int
    studentCount: int
    remainingSeats: int
    enrollmentOpen: bool
    enrollmentStatus: EnrollmentStatus
    page: int = Field(..., ge=1)
    pageSize: int = Field(..., ge=1, le=100)
    total: int = Field(..., ge=0)
    items: list[ClassRosterStudent] = Field(default_factory=list)


class JoinClassRequest(BaseModel):
    """Student request to join a classroom by join code."""

    code: str = Field(..., min_length=1, max_length=32)

    @field_validator("code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("Class code must not be empty.")
        return cleaned


class AssignmentDraftRequest(BaseModel):
    """Create or update a draft assignment."""

    id: str = Field(..., min_length=1, max_length=64)
    classId: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    questions: list[str] = Field(..., min_length=1, max_length=100)
    published: bool = False
    version: int = Field(default=0, ge=0)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Assignment title must not be empty.")
        return cleaned

    @field_validator("questions")
    @classmethod
    def _clean_questions(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value]
        if any(not item for item in cleaned):
            raise ValueError("Every question must be non-empty.")
        return cleaned


class AssignmentPublishRequest(BaseModel):
    """Publish a draft assignment with optimistic concurrency version."""

    version: int = Field(..., ge=1)


class AttemptTaskRequest(BaseModel):
    """Open or resume an assignment question attempt via '<assignmentId>:<index>'."""

    task: str = Field(..., min_length=3, max_length=128)
