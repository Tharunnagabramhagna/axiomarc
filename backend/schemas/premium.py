"""Pydantic contracts for AxiomArc Phase 3 — Premium Product Experience."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Chat Studio (Conversation Management)
# ---------------------------------------------------------------------------


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    folder: str | None = Field(default=None, max_length=64)
    isPinned: bool | None = None
    isArchived: bool | None = None


class ConversationListItem(BaseModel):
    id: str
    title: str
    folder: str
    topic: str | None = None
    language: str
    isPinned: bool
    isArchived: bool
    messageCount: int
    createdAt: datetime
    updatedAt: datetime


class MessageEditRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


# ---------------------------------------------------------------------------
# ArcNotes (Smart Notebook)
# ---------------------------------------------------------------------------


class NotebookEntryCreateRequest(BaseModel):
    notebookName: str = Field(default="General", min_length=1, max_length=80)
    topicId: str = Field(default="general", max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    contentText: str = Field(default="", max_length=8000)
    formulaText: str = Field(default="", max_length=500)
    sourceType: Literal["user_note", "ai_explanation", "formula", "verified_solution", "mistake_fix"] = "user_note"
    sourceRef: str | None = Field(default=None, max_length=128)
    provenance: str = Field(default="user_authored", max_length=32)


class NotebookEntryUpdateRequest(BaseModel):
    notebookName: str | None = Field(default=None, min_length=1, max_length=80)
    topicId: str | None = Field(default=None, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    contentText: str | None = Field(default=None, max_length=8000)
    formulaText: str | None = Field(default=None, max_length=500)
    isBookmarked: bool | None = None
    isArchived: bool | None = None


class NotebookEntryResponse(BaseModel):
    id: str
    notebookName: str
    topicId: str
    title: str
    contentText: str
    formulaText: str
    sourceType: str
    sourceRef: str | None = None
    provenance: str
    isBookmarked: bool
    isArchived: bool
    createdAt: datetime
    updatedAt: datetime


# ---------------------------------------------------------------------------
# AI Formula Vault
# ---------------------------------------------------------------------------


class FormulaItem(BaseModel):
    id: str
    subject: Literal["maths", "physics"]
    topicId: str
    gradeLevel: str
    conceptId: str
    name: str
    expression: str
    variables: dict[str, str]
    units: str
    conditions: str
    domainNote: str
    explanation: str
    example: str
    provenance: Literal["curated_standard", "sympy_checked"]
    isFavorite: bool = False


# ---------------------------------------------------------------------------
# Focus Studio
# ---------------------------------------------------------------------------


class FocusStartRequest(BaseModel):
    label: str = Field(default="Focused Study", min_length=1, max_length=160)
    durationMinutes: int = Field(default=25, ge=5, le=120)
    breakMinutes: int = Field(default=5, ge=1, le=30)


class FocusSessionResponse(BaseModel):
    id: str
    label: str
    durationMinutes: int
    breakMinutes: int
    status: str
    startedAt: datetime
    endsAt: datetime
    remainingSeconds: int
    completedAt: datetime | None = None


# ---------------------------------------------------------------------------
# ArcConnect (Notifications)
# ---------------------------------------------------------------------------


class NotificationResponse(BaseModel):
    id: str
    category: str
    title: str
    body: str
    linkPath: str
    isRead: bool
    readAt: datetime | None = None
    createdAt: datetime


class NotificationListResponse(BaseModel):
    unreadCount: int
    items: list[NotificationResponse]


class NotificationPreferencesSchema(BaseModel):
    assignmentsEnabled: bool = True
    examsEnabled: bool = True
    studyRemindersEnabled: bool = True
    milestonesEnabled: bool = True
    securityEnabled: bool = True


# ---------------------------------------------------------------------------
# ArcAchievements
# ---------------------------------------------------------------------------


class AchievementItem(BaseModel):
    id: str
    title: str
    description: str
    rule: str
    unlocked: bool
    progressCurrent: int
    progressTarget: int
    evidenceNote: str | None = None
    awardedAt: datetime | None = None


# ---------------------------------------------------------------------------
# ArcShare (Export & Sharing)
# ---------------------------------------------------------------------------


class ShareCreateRequest(BaseModel):
    exportType: Literal["explanation", "note", "formula", "study_plan", "readiness", "classroom_report"]
    title: str = Field(..., min_length=1, max_length=200)
    content: dict[str, Any] = Field(default_factory=dict)
    provenance: str = Field(default="user_authored", max_length=32)
    expiresHours: int = Field(default=72, ge=1, le=720)


class ShareResponse(BaseModel):
    id: str
    token: str
    exportType: str
    title: str
    provenance: str
    expiresAt: datetime | None = None
    revokedAt: datetime | None = None
    createdAt: datetime


class PdfExportRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    bodyLines: list[str] = Field(..., min_length=1, max_length=200)
    formula: str = Field(default="", max_length=400)
    provenanceLabel: str = Field(default="Curated Educational Content", max_length=80)
    language: Literal["en", "hi"] = "en"
