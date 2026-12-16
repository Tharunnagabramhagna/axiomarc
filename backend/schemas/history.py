"""Schemas for student attempt history (GET /api/history)."""

from pydantic import BaseModel, Field

from backend.schemas.attempts import AttemptMode, AttemptSummary

HistoryMode = AttemptMode


class HistoryResponse(BaseModel):
    """Owned attempt history filtered by class or private mode."""

    mode: AttemptMode
    items: list[AttemptSummary] = Field(default_factory=list)
