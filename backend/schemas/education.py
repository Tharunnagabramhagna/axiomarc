"""Pydantic contracts for AxiomArc Phase 2 — Education & Examination Intelligence."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

Difficulty = Literal["foundational", "standard", "challenge"]
QuestionType = Literal["numerical", "algebraic", "equation", "mcq", "step_based", "conceptual"]
QuestionStatus = Literal["draft", "approved", "archived"]
VerificationStatus = Literal["verified", "needs_review", "rejected", "unsupported"]
ExamMode = Literal["practice", "timed_mock", "published_assessment"]
ExamStatus = Literal["draft", "ready", "published", "archived"]
ExamSessionStatus = Literal["in_progress", "submitted", "expired", "evaluated", "requires_review"]
CopilotDraftType = Literal[
    "lesson_plan",
    "explanation",
    "activity",
    "practice_questions",
    "homework",
    "exam_draft",
    "rubric",
    "misconception_guide",
]
VariantTier = Literal["baseline", "reinforcement", "standard", "stretch"]


# ---------------------------------------------------------------------------
# Rubric & Question Vault (Feature: Question Vault)
# ---------------------------------------------------------------------------


class RubricCriterion(BaseModel):
    id: str = Field(..., min_length=1, max_length=48)
    label: str = Field(..., min_length=1, max_length=180)
    maxMarks: float = Field(..., gt=0, le=100)
    expectedEvidence: str = Field(default="", max_length=500)
    alternativeMethods: list[str] = Field(default_factory=list, max_length=10)
    dependsOn: list[str] = Field(default_factory=list, max_length=10)
    followThrough: bool = False
    requiresManualReview: bool = False


class QuestionCreateRequest(BaseModel):
    subject: Literal["maths", "physics"] = "maths"
    gradeLevel: str = Field(default="Class 10", min_length=1, max_length=32)
    topicId: str = Field(..., min_length=1, max_length=64)
    conceptId: str | None = Field(default=None, max_length=64)
    difficulty: Difficulty = "standard"
    questionType: QuestionType = "equation"
    promptText: str = Field(..., min_length=3, max_length=2000)
    options: list[str] = Field(default_factory=list, max_length=8)
    expectedAnswer: str = Field(default="", max_length=500)
    acceptedAnswers: list[str] = Field(default_factory=list, max_length=10)
    domainNote: str = Field(default="real", max_length=120)
    solutionOutline: str = Field(default="", max_length=2000)
    maxMarks: float = Field(default=2.0, gt=0, le=100)
    rubric: list[RubricCriterion] = Field(default_factory=list, max_length=20)
    classId: str | None = None


class QuestionUpdateRequest(BaseModel):
    promptText: str | None = Field(default=None, min_length=3, max_length=2000)
    options: list[str] | None = None
    expectedAnswer: str | None = Field(default=None, max_length=500)
    acceptedAnswers: list[str] | None = None
    domainNote: str | None = None
    solutionOutline: str | None = None
    difficulty: Difficulty | None = None
    maxMarks: float | None = Field(default=None, gt=0, le=100)
    rubric: list[RubricCriterion] | None = None


class QuestionGenerateRequest(BaseModel):
    prompt: str = Field(default="", max_length=500)
    subject: Literal["maths", "physics"] = "maths"
    gradeLevel: str = Field(default="Class 10", max_length=32)
    topicId: str = Field(default="quadratic", max_length=64)
    difficulty: Difficulty = "standard"
    count: int = Field(default=5, ge=1, le=20)
    questionType: QuestionType = "equation"
    maxMarks: float = Field(default=2.0, gt=0, le=20)


class QuestionResponse(BaseModel):
    id: str
    subject: str
    gradeLevel: str
    topicId: str
    conceptId: str
    difficulty: str
    questionType: str
    status: str
    source: str
    promptText: str
    options: list[str]
    expectedAnswer: str | None = None
    acceptedAnswers: list[str] = Field(default_factory=list)
    domainNote: str
    solutionOutline: str | None = None
    maxMarks: float
    verificationStatus: str
    verificationNote: str
    version: int
    rubric: list[RubricCriterion] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime
    approvedAt: datetime | None = None


class QuestionGenerateResponse(BaseModel):
    createdCount: int
    verifiedCount: int
    needsReviewCount: int
    rejectedCount: int
    duplicateSkippedCount: int
    source: str
    questions: list[QuestionResponse]
    rejectedReasons: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Study Navigator (Feature: AI Study Planner)
# ---------------------------------------------------------------------------


class StudyPlanCreateRequest(BaseModel):
    title: str = Field(default="Exam Study Plan", min_length=2, max_length=180)
    subject: Literal["maths", "physics"] = "maths"
    examDate: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    dailyMinutes: int = Field(default=60, ge=15, le=480)
    sessionMinutes: int = Field(default=30, ge=15, le=120)
    preferredDays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6], min_length=1, max_length=7)
    difficultyPref: Difficulty = "standard"
    topics: list[str] = Field(default_factory=list, max_length=15)
    goalsText: str = Field(default="", max_length=1000)
    language: Literal["en", "hi"] = "en"


class StudyTaskResponse(BaseModel):
    id: int
    scheduledDate: str
    topicId: str
    conceptId: str
    title: str
    taskType: str
    durationMinutes: int
    practicePrompt: str
    status: str
    reason: str
    orderIndex: int
    completedAt: datetime | None = None


class StudyTaskUpdateRequest(BaseModel):
    status: Literal["pending", "completed", "missed", "rescheduled"] | None = None
    scheduledDate: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class StudyPlanResponse(BaseModel):
    id: str
    title: str
    subject: str
    examDate: str
    dailyMinutes: int
    sessionMinutes: int
    preferredDays: list[int]
    difficultyPref: str
    topics: list[str]
    goalsText: str
    status: str
    usesPersonalization: bool
    summaryNote: str
    completedTasks: int
    totalTasks: int
    totalMinutesScheduled: int
    tasks: list[StudyTaskResponse]
    createdAt: datetime
    updatedAt: datetime


# ---------------------------------------------------------------------------
# Exam Studio & Smart Marking
# ---------------------------------------------------------------------------


class ExamCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    subject: Literal["maths", "physics"] = "maths"
    gradeLevel: str = Field(default="Class 10", max_length=32)
    topics: list[str] = Field(default_factory=list, max_length=15)
    difficulty: Difficulty = "standard"
    mode: ExamMode = "timed_mock"
    durationMinutes: int = Field(default=30, ge=5, le=240)
    questionCount: int = Field(default=4, ge=1, le=30)
    questionTypes: list[QuestionType] = Field(default_factory=list, max_length=6)
    questionIds: list[str] = Field(default_factory=list, max_length=30)
    classId: str | None = None
    hintsAllowed: bool = False
    revealAfterSubmit: bool = True


class ExamQuestionPublic(BaseModel):
    snapshotId: int
    orderIndex: int
    promptText: str
    questionType: str
    options: list[str]
    topicId: str
    conceptId: str
    difficulty: str
    maxMarks: float
    verificationStatus: str
    # Protected fields: ONLY populated when authorized (teacher owner or post-submit reveal allowed)
    expectedAnswer: str | None = None
    rubric: list[RubricCriterion] = Field(default_factory=list)


class ExamDefinitionResponse(BaseModel):
    id: str
    title: str
    subject: str
    gradeLevel: str
    topics: list[str]
    difficulty: str
    mode: str
    status: str
    durationMinutes: int
    totalMarks: float
    hintsAllowed: bool
    revealAfterSubmit: bool
    classId: str | None = None
    questionCount: int
    questions: list[ExamQuestionPublic] = Field(default_factory=list)
    createdAt: datetime
    publishedAt: datetime | None = None


class ExamResponseSaveRequest(BaseModel):
    snapshotId: int
    answerText: str = Field(default="", max_length=2000)
    workingLines: list[str] = Field(default_factory=list, max_length=40)


class CriterionMark(BaseModel):
    criterionId: str
    label: str
    awardedMarks: float
    maxMarks: float
    status: Literal["awarded", "partial", "not_awarded", "requires_review", "follow_through"]
    evidence: str
    reason: str


class ExamResponseView(BaseModel):
    id: int
    snapshotId: int
    orderIndex: int
    promptText: str
    questionType: str
    answerText: str
    workingLines: list[str]
    version: int
    suggestedScore: float | None = None
    approvedScore: float | None = None
    maxScore: float
    status: str
    criterionMarks: list[CriterionMark] = Field(default_factory=list)
    feedbackText: str = ""
    provenance: str = "needs_clarification"
    expectedAnswer: str | None = None


class ExamSessionResponse(BaseModel):
    id: str
    examId: str
    examTitle: str
    mode: str
    status: str
    attemptNumber: int
    startedAt: datetime
    expiresAt: datetime
    serverNow: datetime
    remainingSeconds: int
    submittedAt: datetime | None = None
    totalScore: float | None = None
    maxScore: float
    requiresManualReview: bool
    hintsAllowed: bool
    answerLocked: bool
    questions: list[ExamQuestionPublic]
    responses: list[ExamResponseView]
    evaluationSummary: dict[str, Any] = Field(default_factory=dict)


class ExamSubmitRequest(BaseModel):
    requestId: str = Field(..., min_length=4, max_length=128)


class MarkingAdjustmentRequest(BaseModel):
    adjustedScore: float = Field(..., ge=0, le=100)
    reason: str = Field(..., min_length=3, max_length=500)
    criterionOverrides: list[dict[str, Any]] = Field(default_factory=list, max_length=20)


# ---------------------------------------------------------------------------
# AnswerSheet AI
# ---------------------------------------------------------------------------


class AnswerSheetPageCorrectionRequest(BaseModel):
    extractedQuestions: list[dict[str, Any]] = Field(default_factory=list, max_length=30)
    note: str = Field(default="", max_length=500)


class AnswerSheetPageView(BaseModel):
    id: int
    pageNumber: int
    mimeType: str
    byteSize: int
    widthPx: int
    heightPx: int
    extracted: dict[str, Any]
    corrected: dict[str, Any] | None = None
    flags: list[str] = Field(default_factory=list)


class AnswerSheetResponse(BaseModel):
    id: str
    title: str
    status: str
    extractionSource: str
    totalSuggestedScore: float | None = None
    totalApprovedScore: float | None = None
    maxScore: float
    flags: list[str] = Field(default_factory=list)
    report: dict[str, Any] = Field(default_factory=dict)
    pages: list[AnswerSheetPageView] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime


# ---------------------------------------------------------------------------
# Exam Readiness
# ---------------------------------------------------------------------------


class TopicReadinessItem(BaseModel):
    topicId: str
    topicLabel: str
    status: Literal["not_assessed", "insufficient_evidence", "developing", "strong_evidence"]
    scorePercent: float | None = None
    evidenceCount: int
    distinctProblems: int
    independentExamCount: int
    assistedCount: int
    recurringMistakes: int
    recommendedAction: str


class ExamReadinessResponse(BaseModel):
    usesPersonalization: bool
    hasSufficientOverallEvidence: bool
    overallReadinessPercent: float | None = None
    overallLabel: str
    strongTopics: list[str]
    weakTopics: list[str]
    unassessedTopics: list[str]
    topics: list[TopicReadinessItem]
    independentExamSessions: int
    disclaimer: str
    recommendedActions: list[str]


# ---------------------------------------------------------------------------
# AI Teacher Copilot
# ---------------------------------------------------------------------------


class CopilotGenerateRequest(BaseModel):
    draftType: CopilotDraftType
    prompt: str = Field(..., min_length=3, max_length=1000)
    topicId: str = Field(default="quadratic", max_length=64)
    gradeLevel: str = Field(default="Class 10", max_length=32)
    durationMinutes: int = Field(default=40, ge=10, le=180)
    classId: str | None = None
    language: Literal["en", "hi"] = "en"


class CopilotDraftUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    content: dict[str, Any] | None = None
    status: Literal["draft", "approved", "archived"] | None = None


class CopilotDraftResponse(BaseModel):
    id: str
    draftType: str
    title: str
    topicId: str
    gradeLevel: str
    classId: str | None = None
    promptText: str
    content: dict[str, Any]
    provenance: str
    status: str
    createdAt: datetime
    updatedAt: datetime


# ---------------------------------------------------------------------------
# Classroom Intelligence Heatmap
# ---------------------------------------------------------------------------


class HeatmapCell(BaseModel):
    topicId: str
    topicLabel: str
    status: Literal["no_evidence", "insufficient_evidence", "developing", "strong_performance"]
    observationCount: int
    distinctStudents: int
    correctCount: int
    incorrectCount: int
    accuracyPercent: float | None = None
    suppressed: bool = False
    commonMistake: str | None = None


class ClassroomIntelligenceResponse(BaseModel):
    classId: str
    className: str
    enrolledStudents: int
    smallGroupThreshold: int
    excludesPrivatePractice: bool
    completionRatePercent: float | None = None
    cells: list[HeatmapCell]
    topMisconceptions: list[dict[str, Any]]
    teachingPriorities: list[str]
    disclaimer: str


# ---------------------------------------------------------------------------
# Adaptive Assignments
# ---------------------------------------------------------------------------


class AdaptiveAssignmentCreateRequest(BaseModel):
    classId: str
    title: str = Field(..., min_length=2, max_length=200)
    topicId: str = Field(..., min_length=1, max_length=64)
    learningObjective: str = Field(default="", max_length=500)
    difficultyRange: str = Field(default="foundational..challenge", max_length=64)
    questionIds: list[str] = Field(..., min_length=1, max_length=40)


class AdaptivePublishRequest(BaseModel):
    requestId: str = Field(..., min_length=4, max_length=128)


class AdaptiveAssignmentResponse(BaseModel):
    id: str
    classId: str
    title: str
    topicId: str
    learningObjective: str
    difficultyRange: str
    totalMarks: float
    status: str
    poolCount: int
    allocatedStudentCount: int
    tierBreakdown: dict[str, int] = Field(default_factory=dict)
    createdAt: datetime
    publishedAt: datetime | None = None


class StudentAdaptiveVariantResponse(BaseModel):
    assignmentId: str
    title: str
    topicId: str
    learningObjective: str
    variantTier: str
    allocationReason: str
    status: str
    totalMarks: float
    questions: list[dict[str, Any]]
    assignedAt: datetime


def _decimal_to_float(val: Decimal | float | None) -> float | None:
    if val is None:
        return None
    return float(Decimal(str(val)).quantize(Decimal("0.01")))
