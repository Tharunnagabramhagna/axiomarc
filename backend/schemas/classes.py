"""Schemas for classrooms, join codes, assignments, and task-linked attempts."""

from pydantic import BaseModel, Field, field_validator


class ClassroomItem(BaseModel):
    """Classroom metadata visible to teachers (with code) or enrolled students."""

    id: str
    name: str
    code: str | None = None
    studentCount: int | None = None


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
    """Teacher request to create a classroom."""

    name: str = Field(..., min_length=1, max_length=150)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Class name must not be empty.")
        return cleaned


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
