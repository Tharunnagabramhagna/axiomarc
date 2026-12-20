"""Schemas for intent-aware AI Tutor chat conversations and personal practice analytics."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from backend.schemas.common import Language

IntentCategory = Literal[
    "conceptual_question",
    "math_definition",
    "formula_explanation",
    "theory_question",
    "follow_up_question",
    "new_math_problem",
    "submitted_math_working",
    "handwritten_or_image_working",
    "hint_request",
    "answer_reveal_request",
    "step_correction_confirmation",
    "unsupported_or_off_topic",
]

ReasoningSource = Literal["gemini", "sympy", "sympy_and_gemini", "deterministic_fallback"]


class ChatMessageCreateRequest(BaseModel):
    """Send a natural-language question, follow-up, or math working to the AI Tutor."""

    conversationId: str | None = Field(default=None, min_length=1, max_length=64)
    attemptId: str | None = Field(default=None, min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=4000)
    problemText: str | None = Field(default=None, max_length=4000)
    workingLines: list[str] = Field(default_factory=list, max_length=50)
    answerLocked: bool | None = None
    language: Language = "en"
    mode: Literal["private", "assignment"] = "private"
    teachingMode: Literal[
        "beginner",
        "socratic",
        "exam_prep",
        "revision",
        "deep_learning",
        "challenge",
        "teacher",
    ] | None = None

    @field_validator("message")
    @classmethod
    def _clean_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned


class ChatMessageItem(BaseModel):
    """Persisted turn in an AI Tutor conversation."""

    id: int
    role: Literal["user", "assistant"]
    intent: IntentCategory | None = None
    content: str
    structured: dict[str, Any] | None = None
    createdAt: datetime


class ChatConversationSummary(BaseModel):
    """Lightweight metadata for a persisted tutoring conversation."""

    id: str
    title: str
    mode: Literal["private", "assignment"]
    attemptId: str | None = None
    problemText: str = ""
    topic: str | None = None
    language: Language = "en"
    updatedAt: datetime


class ChatConversationDetail(ChatConversationSummary):
    """Full conversation including ordered message history."""

    messages: list[ChatMessageItem] = Field(default_factory=list)


class ChatTurnResponse(BaseModel):
    """Structured AI Tutor reply preserving intent classification and PS-4 safety."""

    conversationId: str
    intent: IntentCategory
    usedSympy: bool
    reasoningSource: ReasoningSource
    answerLocked: bool
    reply: str
    topic: str | None = None
    teachingMode: str = "socratic"
    provenance: str = "gemini_explanation"
    stepVerdicts: list[dict[str, Any]] = Field(default_factory=list)
    verification: dict[str, Any] | None = None
    conversation: ChatConversationSummary
    messages: list[ChatMessageItem] = Field(default_factory=list)


class PracticeMetricBucket(BaseModel):
    """Label and count bucket for mistake or topic breakdown."""

    label: str
    key: str
    count: int


class PracticeActivityPoint(BaseModel):
    """Daily personal practice activity count."""

    date: str
    attempts: int
    checks: int


class PersonalPracticeAnalyticsResponse(BaseModel):
    """Strictly owner-isolated personal AI practice analytics for teachers or students."""

    scope: Literal["personal_private"] = "personal_private"
    problemsAttempted: int = 0
    problemsCompleted: int = 0
    verifiedCorrectSolutions: int = 0
    totalChecks: int = 0
    accuracyRate: float = 0.0
    conversationsCount: int = 0
    activityOverTime: list[PracticeActivityPoint] = Field(default_factory=list)
    mistakeCategories: list[PracticeMetricBucket] = Field(default_factory=list)
    topicBreakdown: list[PracticeMetricBucket] = Field(default_factory=list)
    recentProblems: list[dict[str, Any]] = Field(default_factory=list)
