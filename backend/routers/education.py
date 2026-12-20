"""Unified AxiomArc Phase 2 Education & Examination Intelligence API router."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, File, Form, Path, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import Settings
from backend.core.errors import AppError
from backend.core.rate_limit import enforce_rate_limit
from backend.dependencies import (
    UserContext,
    get_app_settings,
    get_current_user,
    get_db_session,
)
from backend.schemas.common import Language
from backend.schemas.education import (
    AdaptiveAssignmentCreateRequest,
    AdaptiveAssignmentResponse,
    AdaptivePublishRequest,
    AnswerSheetPageCorrectionRequest,
    AnswerSheetResponse,
    ClassroomIntelligenceResponse,
    CopilotDraftResponse,
    CopilotDraftUpdateRequest,
    CopilotGenerateRequest,
    ExamCreateRequest,
    ExamDefinitionResponse,
    ExamReadinessResponse,
    ExamResponseSaveRequest,
    ExamSessionResponse,
    ExamSubmitRequest,
    MarkingAdjustmentRequest,
    QuestionCreateRequest,
    QuestionGenerateRequest,
    QuestionGenerateResponse,
    QuestionResponse,
    QuestionUpdateRequest,
    StudentAdaptiveVariantResponse,
    StudyPlanCreateRequest,
    StudyPlanResponse,
    StudyTaskUpdateRequest,
)
from backend.services.adaptive_assignment_service import (
    _serialize_adaptive,
    create_adaptive_assignment,
    list_student_adaptive_variants,
    publish_and_allocate_adaptive_assignment,
)
from backend.services.answer_sheet_service import (
    apply_page_correction_and_evaluate,
    create_answer_sheet_submission,
    serialize_answer_sheet,
)
from backend.services.classroom_intelligence_service import build_classroom_intelligence
from backend.services.exam_readiness_service import compute_exam_readiness
from backend.services.exam_studio_service import (
    create_exam_definition,
    list_accessible_exams,
    publish_exam_definition,
    save_exam_response,
    start_or_resume_exam_session,
    submit_exam_session,
)
from backend.services.question_vault_service import (
    create_question,
    generate_candidate_questions,
    list_questions,
    serialize_question,
    transition_question_status,
    update_question_versioned,
)
from backend.services.smart_marking_service import apply_teacher_mark_adjustment
from backend.services.study_navigator_service import (
    create_study_plan,
    list_study_plans,
    regenerate_study_plan_preserving_completed,
    update_study_task,
)
from backend.services.teacher_copilot_service import (
    generate_copilot_draft,
    list_copilot_drafts,
    update_copilot_draft,
)
from database.models import AdaptiveAssignment, AnswerSheetSubmission, Class, ExamDefinition, ExamSession, User

router = APIRouter(tags=["education-phase2"])


def _actor_pk(user: UserContext) -> int:
    try:
        return int(user.user_id)
    except ValueError as exc:
        raise AppError(
            code="INVALID_USER",
            message="Authenticated user ID is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


def _require_teacher(user: UserContext) -> int:
    if user.role != "teacher":
        raise AppError(
            code="FORBIDDEN",
            message="Teacher access is required for this resource.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return _actor_pk(user)


# ---------------------------------------------------------------------------
# Question Vault (Teacher-owned, answer keys & rubrics strictly protected)
# ---------------------------------------------------------------------------


@router.get("/questions", response_model=list[QuestionResponse])
def get_question_vault(
    topicId: str | None = Query(default=None),
    difficulty: str | None = Query(default=None),
    questionStatus: str | None = Query(default=None),
    questionType: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[QuestionResponse]:
    uid = _require_teacher(user)
    rows = list_questions(
        db,
        owner_id=uid,
        topic_id=topicId,
        difficulty=difficulty,
        question_status=questionStatus,
        question_type=questionType,
        search=search,
        limit=limit,
        offset=offset,
    )
    return [serialize_question(r, include_answer_key=True) for r in rows]


@router.post("/questions", response_model=QuestionResponse, status_code=status.HTTP_201_CREATED)
def create_vault_question(
    payload: QuestionCreateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> QuestionResponse:
    uid = _require_teacher(user)
    row = create_question(db, owner_id=uid, payload=payload)
    return serialize_question(row, include_answer_key=True)


@router.post("/questions/generate", response_model=QuestionGenerateResponse)
async def generate_vault_questions(
    payload: QuestionGenerateRequest,
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> QuestionGenerateResponse:
    uid = _require_teacher(user)
    enforce_rate_limit(
        settings=settings,
        key=f"qgen:user:{uid}",
        limit=30,
        message="Too many question generation requests. Please wait a moment.",
    )
    return await asyncio.to_thread(generate_candidate_questions, db, owner_id=uid, req=payload)


@router.patch("/questions/{question_id}", response_model=QuestionResponse)
def update_vault_question(
    question_id: str,
    payload: QuestionUpdateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> QuestionResponse:
    uid = _require_teacher(user)
    row = update_question_versioned(db, owner_id=uid, question_public_id=question_id, payload=payload)
    return serialize_question(row, include_answer_key=True)


@router.post("/questions/{question_id}/approve", response_model=QuestionResponse)
def approve_vault_question(
    question_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> QuestionResponse:
    uid = _require_teacher(user)
    row = transition_question_status(db, owner_id=uid, question_public_id=question_id, target_status="approved")
    return serialize_question(row, include_answer_key=True)


@router.post("/questions/{question_id}/archive", response_model=QuestionResponse)
def archive_vault_question(
    question_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> QuestionResponse:
    uid = _require_teacher(user)
    row = transition_question_status(db, owner_id=uid, question_public_id=question_id, target_status="archived")
    return serialize_question(row, include_answer_key=True)


# ---------------------------------------------------------------------------
# Study Navigator (Private study planner)
# ---------------------------------------------------------------------------


@router.get("/study-plans", response_model=list[StudyPlanResponse])
def get_my_study_plans(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[StudyPlanResponse]:
    return list_study_plans(db, user_id=_actor_pk(user))


@router.post("/study-plans", response_model=StudyPlanResponse, status_code=status.HTTP_201_CREATED)
def create_my_study_plan(
    payload: StudyPlanCreateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> StudyPlanResponse:
    db_user = db.get(User, _actor_pk(user))
    if db_user is None:
        raise AppError(code="UNAUTHORIZED", message="User not found.", status_code=status.HTTP_401_UNAUTHORIZED)
    return create_study_plan(db, user=db_user, payload=payload)


@router.patch("/study-plans/{plan_id}/tasks/{task_id}", response_model=StudyPlanResponse)
def patch_study_task(
    plan_id: str,
    task_id: int = Path(..., ge=1),
    payload: StudyTaskUpdateRequest = ...,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> StudyPlanResponse:
    return update_study_task(db, user_id=_actor_pk(user), plan_public_id=plan_id, task_id=task_id, payload=payload)


@router.post("/study-plans/{plan_id}/regenerate", response_model=StudyPlanResponse)
def regenerate_plan(
    plan_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> StudyPlanResponse:
    db_user = db.get(User, _actor_pk(user))
    if db_user is None:
        raise AppError(code="UNAUTHORIZED", message="User not found.", status_code=status.HTTP_401_UNAUTHORIZED)
    return regenerate_study_plan_preserving_completed(db, user=db_user, plan_public_id=plan_id)


# ---------------------------------------------------------------------------
# Exam Studio & Smart Marking
# ---------------------------------------------------------------------------


@router.get("/exams", response_model=list[ExamDefinitionResponse])
def get_exams(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[ExamDefinitionResponse]:
    return list_accessible_exams(db, user_id=_actor_pk(user), role=user.role)


@router.post("/exams", response_model=ExamDefinitionResponse, status_code=status.HTTP_201_CREATED)
def create_exam(
    payload: ExamCreateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ExamDefinitionResponse:
    return create_exam_definition(db, owner_id=_actor_pk(user), owner_role=user.role, payload=payload)


@router.post("/exams/{exam_id}/publish", response_model=ExamDefinitionResponse)
def publish_exam(
    exam_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ExamDefinitionResponse:
    uid = _require_teacher(user)
    return publish_exam_definition(db, teacher_id=uid, exam_public_id=exam_id)


@router.post("/exams/{exam_id}/start", response_model=ExamSessionResponse)
def start_exam(
    exam_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ExamSessionResponse:
    return start_or_resume_exam_session(db, user_id=_actor_pk(user), exam_public_id=exam_id)


@router.get("/exam-sessions", response_model=list[ExamSessionResponse])
def list_my_exam_sessions(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[ExamSessionResponse]:
    from backend.services.exam_studio_service import _serialize_session

    uid = _actor_pk(user)
    sessions = list(
        db.scalars(
            select(ExamSession)
            .where(ExamSession.user_id == uid)
            .order_by(ExamSession.started_at.desc())
            .limit(30)
        ).all()
    )
    out: list[ExamSessionResponse] = []
    for s in sessions:
        exam = db.get(ExamDefinition, s.exam_id)
        if exam is not None:
            out.append(_serialize_session(db, s, exam))
    return out


@router.put("/exam-sessions/{session_id}/responses", response_model=ExamSessionResponse)
def autosave_exam_response(
    session_id: str,
    payload: ExamResponseSaveRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ExamSessionResponse:
    return save_exam_response(db, user_id=_actor_pk(user), session_public_id=session_id, payload=payload)


@router.post("/exam-sessions/{session_id}/submit", response_model=ExamSessionResponse)
async def submit_exam(
    session_id: str,
    payload: ExamSubmitRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ExamSessionResponse:
    return await asyncio.to_thread(
        submit_exam_session,
        db,
        user_id=_actor_pk(user),
        session_public_id=session_id,
        submit_request_id=payload.requestId,
    )


@router.post("/marking/responses/{response_id}/adjust")
def adjust_response_mark(
    response_id: int = Path(..., ge=1),
    payload: MarkingAdjustmentRequest = ...,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    uid = _require_teacher(user)
    resp = apply_teacher_mark_adjustment(db, teacher_id=uid, response_id=response_id, payload=payload)
    return {
        "responseId": resp.id,
        "suggestedScore": float(resp.suggested_score) if resp.suggested_score is not None else None,
        "approvedScore": float(resp.approved_score) if resp.approved_score is not None else None,
        "maxScore": float(resp.max_score),
        "status": resp.status,
        "feedbackText": resp.feedback_text,
    }


# ---------------------------------------------------------------------------
# AnswerSheet AI (Multi-page direct Gemini multimodal; no standalone OCR)
# ---------------------------------------------------------------------------


@router.get("/answer-sheets", response_model=list[AnswerSheetResponse])
def list_my_answer_sheets(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[AnswerSheetResponse]:
    uid = _actor_pk(user)
    rows = list(
        db.scalars(
            select(AnswerSheetSubmission)
            .where(AnswerSheetSubmission.user_id == uid)
            .order_by(AnswerSheetSubmission.created_at.desc())
            .limit(30)
        ).all()
    )
    return [serialize_answer_sheet(r) for r in rows]


@router.post("/answer-sheets", response_model=AnswerSheetResponse, status_code=status.HTTP_201_CREATED)
async def upload_answer_sheet(
    title: str = Form(default="Handwritten Answer Sheet"),
    files: list[UploadFile] = File(...),
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> AnswerSheetResponse:
    uid = _actor_pk(user)
    enforce_rate_limit(
        settings=settings,
        key=f"answersheet:user:{uid}",
        limit=20,
        message="Too many answer-sheet uploads. Please wait a moment.",
    )
    payload_bytes: list[tuple[bytes, str]] = []
    for f in files[:11]:
        data = await f.read(5 * 1024 * 1024 + 1)
        payload_bytes.append((data, f.content_type or "application/octet-stream"))
    sub = create_answer_sheet_submission(
        db,
        user_id=uid,
        title=title,
        files_data=payload_bytes,
        gemini_configured=bool(settings.gemini_api_key),
    )
    return serialize_answer_sheet(sub)


@router.patch("/answer-sheets/{submission_id}/pages/{page_number}", response_model=AnswerSheetResponse)
def correct_answer_sheet_page(
    submission_id: str,
    page_number: int = Path(..., ge=1, le=20),
    payload: AnswerSheetPageCorrectionRequest = ...,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> AnswerSheetResponse:
    sub = apply_page_correction_and_evaluate(
        db,
        owner_id=_actor_pk(user),
        submission_public_id=submission_id,
        page_number=page_number,
        payload=payload,
    )
    return serialize_answer_sheet(sub)


# ---------------------------------------------------------------------------
# Exam Readiness
# ---------------------------------------------------------------------------


@router.get("/exam-readiness", response_model=ExamReadinessResponse)
def get_exam_readiness(
    topics: str | None = Query(default=None, description="Comma-separated syllabus topics"),
    language: Language | None = Query(default=None),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ExamReadinessResponse:
    db_user = db.get(User, _actor_pk(user))
    if db_user is None:
        raise AppError(code="UNAUTHORIZED", message="User not found.", status_code=status.HTTP_401_UNAUTHORIZED)
    t_list = [t.strip() for t in topics.split(",") if t.strip()] if topics else None
    lang = language or db_user.language or "en"
    return compute_exam_readiness(db, user=db_user, syllabus_topics=t_list, language=lang)


# ---------------------------------------------------------------------------
# AI Teacher Copilot
# ---------------------------------------------------------------------------


@router.get("/copilot/drafts", response_model=list[CopilotDraftResponse])
def get_teacher_copilot_drafts(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[CopilotDraftResponse]:
    return list_copilot_drafts(db, teacher_id=_require_teacher(user))


@router.post("/copilot/generate", response_model=CopilotDraftResponse, status_code=status.HTTP_201_CREATED)
def generate_teacher_copilot_draft(
    payload: CopilotGenerateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> CopilotDraftResponse:
    uid = _require_teacher(user)
    return generate_copilot_draft(db, teacher_id=uid, payload=payload)


@router.patch("/copilot/drafts/{draft_id}", response_model=CopilotDraftResponse)
def patch_teacher_copilot_draft(
    draft_id: str,
    payload: CopilotDraftUpdateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> CopilotDraftResponse:
    uid = _require_teacher(user)
    return update_copilot_draft(db, teacher_id=uid, draft_public_id=draft_id, payload=payload)


# ---------------------------------------------------------------------------
# Classroom Intelligence Heatmap
# ---------------------------------------------------------------------------


@router.get("/classes/{class_id}/intelligence", response_model=ClassroomIntelligenceResponse)
def get_classroom_intelligence(
    class_id: str,
    assignmentId: str | None = Query(default=None),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ClassroomIntelligenceResponse:
    uid = _require_teacher(user)
    return build_classroom_intelligence(db, teacher_id=uid, class_public_id=class_id, assignment_id=assignmentId)


# ---------------------------------------------------------------------------
# Adaptive Assignments
# ---------------------------------------------------------------------------


@router.get("/adaptive-assignments", response_model=list[AdaptiveAssignmentResponse])
def list_teacher_adaptive_assignments(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[AdaptiveAssignmentResponse]:
    uid = _require_teacher(user)
    rows = list(
        db.scalars(
            select(AdaptiveAssignment)
            .where(AdaptiveAssignment.teacher_id == uid)
            .order_by(AdaptiveAssignment.created_at.desc())
            .limit(40)
        ).all()
    )
    out: list[AdaptiveAssignmentResponse] = []
    for r in rows:
        cls = db.get(Class, r.class_id)
        if cls is not None:
            out.append(_serialize_adaptive(db, r, cls.public_id))
    return out


@router.post("/adaptive-assignments", response_model=AdaptiveAssignmentResponse, status_code=status.HTTP_201_CREATED)
def create_teacher_adaptive_assignment(
    payload: AdaptiveAssignmentCreateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> AdaptiveAssignmentResponse:
    uid = _require_teacher(user)
    return create_adaptive_assignment(db, teacher_id=uid, payload=payload)


@router.post("/adaptive-assignments/{assignment_id}/publish", response_model=AdaptiveAssignmentResponse)
def publish_teacher_adaptive_assignment(
    assignment_id: str,
    payload: AdaptivePublishRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> AdaptiveAssignmentResponse:
    uid = _require_teacher(user)
    return publish_and_allocate_adaptive_assignment(
        db,
        teacher_id=uid,
        assignment_public_id=assignment_id,
        publish_request_id=payload.requestId,
    )


@router.get("/student/adaptive-assignments", response_model=list[StudentAdaptiveVariantResponse])
def get_my_adaptive_variants(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[StudentAdaptiveVariantResponse]:
    return list_student_adaptive_variants(db, student_id=_actor_pk(user))
