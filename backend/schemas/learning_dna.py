"""Pydantic contracts for AxiomArc Phase 1 Learning DNA, Graph Studio, Math Motion, and Replay."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

TeachingMode = Literal[
    "beginner",
    "socratic",
    "exam_prep",
    "revision",
    "deep_learning",
    "challenge",
    "teacher",
]

VerificationProvenance = Literal[
    "sympy_verified",
    "partially_verified",
    "incorrect_step",
    "gemini_explanation",
    "needs_clarification",
    "verification_unavailable",
    "answer_locked",
]

StepVerdictStatus = Literal["verified", "incorrect", "dependent_on_error", "unverified"]


class StepVerdictItem(BaseModel):
    """Per-line verification provenance produced directly by the backend verifier."""

    lineNumber: int = Field(..., ge=1)
    text: str
    status: StepVerdictStatus
    label: str
    reason: str | None = None


class TeachingModeItem(BaseModel):
    id: TeachingMode
    label: str
    description: str


class LearningDNAPreferencesUpdate(BaseModel):
    teachingMode: TeachingMode | None = None
    personalizationEnabled: bool | None = None


class MistakeDNABucket(BaseModel):
    category: str
    label: str
    occurrenceCount: int
    affectedProblems: int
    totalAssessedProblems: int
    observationPeriodDays: int = 30
    status: Literal["observed_once", "recurring", "improving", "resolved"]
    consecutiveCleanAfter: int
    lastTopicId: str | None = None
    lastConceptId: str | None = None
    recommendedAction: str
    evidenceNote: str
    firstSeenAt: datetime
    lastSeenAt: datetime


class MistakeTrendPoint(BaseModel):
    date: str
    errors: int
    cleanChecks: int


class AdaptiveRecommendation(BaseModel):
    id: str
    conceptId: str
    topicId: str
    title: str
    difficulty: Literal["foundational", "standard", "challenge"]
    reason: str
    practicePrompt: str
    verifiedPrompt: bool = True
    mistakeFocus: str | None = None


class KnowledgeAtlasNode(BaseModel):
    id: str
    topicId: str
    topicLabel: str
    title: str
    summary: str
    prerequisites: list[str]
    verifierSupported: bool
    difficulty: Literal["foundational", "standard", "challenge"]
    state: Literal[
        "not_assessed",
        "learning",
        "developing",
        "proficient",
        "strong_evidence",
    ]
    masteryScore: float | None = None
    evidenceCount: int = 0
    distinctProblems: int = 0
    correctCount: int = 0
    incorrectCount: int = 0
    hintAssistedCount: int = 0
    recurringMistakes: int = 0
    commonMistakes: list[str] = Field(default_factory=list)
    recommendedPracticePrompt: str
    disclaimer: str


class LearningDNAResponse(BaseModel):
    scope: Literal["personal_private"] = "personal_private"
    taxonomyVersion: str = "v1.0"
    teachingMode: TeachingMode = "socratic"
    personalizationEnabled: bool = True
    hasSufficientEvidence: bool = False
    totalVerifiedEvents: int = 0
    totalAssessedProblems: int = 0
    verifiedCompleteCount: int = 0
    strengths: list[str] = Field(default_factory=list)
    weakConcepts: list[str] = Field(default_factory=list)
    recentImprovement: str | None = None
    mistakeDNA: list[MistakeDNABucket] = Field(default_factory=list)
    mistakeTrend: list[MistakeTrendPoint] = Field(default_factory=list)
    recommendations: list[AdaptiveRecommendation] = Field(default_factory=list)
    knowledgeAtlas: list[KnowledgeAtlasNode] = Field(default_factory=list)
    teachingModes: list[TeachingModeItem] = Field(default_factory=list)
    recentEvents: list[dict[str, Any]] = Field(default_factory=list)
    disclaimer: str


class GraphExpressionInput(BaseModel):
    expression: str = Field(..., min_length=1, max_length=120)
    label: str | None = Field(default=None, max_length=40)
    color: str | None = Field(default=None, max_length=24)


class GraphEvaluateRequest(BaseModel):
    expressions: list[GraphExpressionInput] = Field(..., min_length=1, max_length=4)
    xMin: float = Field(default=-10.0, ge=-100.0, le=99.0)
    xMax: float = Field(default=10.0, ge=-99.0, le=100.0)
    samples: int = Field(default=240, ge=40, le=400)
    attemptId: str | None = Field(default=None, max_length=64)
    activeProblem: str | None = Field(default=None, max_length=240)
    language: Literal["en", "hi"] = "en"


class GraphPoint(BaseModel):
    x: float
    y: float


class GraphCurve(BaseModel):
    label: str
    expression: str
    color: str
    category: str
    segments: list[list[GraphPoint]]
    undefinedCount: int = 0


class GraphEvaluateResponse(BaseModel):
    status: Literal["ok", "blocked_answer_lock"] = "ok"
    answerLocked: bool = False
    isIllustrative: bool = False
    xMin: float
    xMax: float
    yMin: float
    yMax: float
    curves: list[GraphCurve] = Field(default_factory=list)
    intersections: list[GraphPoint] = Field(default_factory=list)
    roots: list[GraphPoint] = Field(default_factory=list)
    message: str | None = None
    accessibleDescription: str


class MathMotionRequest(BaseModel):
    problemText: str = Field(..., min_length=1, max_length=240)
    steps: list[str] = Field(default_factory=list, max_length=25)
    attemptId: str | None = Field(default=None, max_length=64)
    useIllustrativePreset: bool = False
    language: Literal["en", "hi"] = "en"


class MathMotionFrame(BaseModel):
    stepNumber: int
    expression: str
    operationLabel: str
    explanation: str
    status: Literal["anchor", "verified", "incorrect", "unverified", "stopped_locked"]
    highlightHint: str | None = None


class MathMotionResponse(BaseModel):
    problemText: str
    answerLocked: bool = True
    isIllustrative: bool = False
    verificationState: VerificationProvenance
    frames: list[MathMotionFrame] = Field(default_factory=list)
    notice: str | None = None


class ReplayAttemptSummary(BaseModel):
    attemptId: str
    mode: Literal["private", "class"]
    problemText: str
    status: str
    attemptCount: int
    answerLocked: bool
    eventCount: int
    mistakeCount: int
    latestOutcome: str | None = None
    updatedAt: datetime | None = None


class ReplayTimelineEvent(BaseModel):
    id: str
    source: Literal["recorded_check", "recorded_event", "retrospective_note"]
    timestamp: datetime | None = None
    stepLabel: str
    workingLines: list[str] = Field(default_factory=list)
    outcome: str | None = None
    provenance: VerificationProvenance
    firstWrongLine: int | None = None
    mistakeCategory: str | None = None
    mistakeCategoryLabel: str | None = None
    hint: str | None = None
    explanation: str | None = None
    attemptNumber: int | None = None


class ReplayDetailResponse(BaseModel):
    attemptId: str
    mode: Literal["private", "class"]
    problemText: str
    status: str
    answerLocked: bool
    timeline: list[ReplayTimelineEvent] = Field(default_factory=list)
    summaryNote: str
