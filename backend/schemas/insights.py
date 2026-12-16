"""Schemas for teacher class misconception insights (GET /api/classes/{id}/insights)."""

from pydantic import BaseModel, Field


class MisconceptionCount(BaseModel):
    """Aggregate distinct-student count for a misconception category."""

    category: str
    categoryLabel: str | None = None
    studentCount: int = Field(..., ge=0)
    suppressed: bool = False


class ClassInsightsResponse(BaseModel):
    """Aggregate-only teacher insights excluding Private Practice."""

    classId: str
    assignmentId: str | None = None
    counts: list[MisconceptionCount] = Field(default_factory=list)
    excludesPrivatePractice: bool = True
    smallGroupThreshold: int = Field(default=3, ge=1)
