"""Attempt lifecycle, confirmation, step checking, reveal, and submission router."""

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import Settings
from backend.core.errors import AppError
from backend.core.rate_limit import enforce_rate_limit
from backend.dependencies import (
    UserContext,
    get_app_settings,
    get_attempt_service,
    get_current_user,
    get_db_session,
)
from backend.schemas.attempts import (
    AttemptCheckRequest,
    AttemptCheckResponse,
    AttemptConfirmRequest,
    AttemptCreateRequest,
    AttemptRevealResponse,
    AttemptSubmitResponse,
    AttemptSummary,
    AttemptUpdateRequest,
)
from backend.schemas.classes import AttemptTaskRequest
from backend.services.attempt_service import AttemptService
from database.models import Assignment, Attempt, Membership, Question

router = APIRouter(prefix="/attempts", tags=["attempts"])


@router.post("", response_model=AttemptSummary, status_code=status.HTTP_201_CREATED)
async def create_attempt(
    payload: AttemptCreateRequest,
    user: UserContext = Depends(get_current_user),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptSummary:
    """Start a new class or private practice attempt awaiting confirmation."""
    return await service.create_attempt(user.user_id, payload)


@router.post("/task", response_model=AttemptSummary)
async def open_task_attempt(
    payload: AttemptTaskRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptSummary:
    """Open or resume an assignment question attempt from '<assignmentId>:<index>'."""
    if user.role != "student":
        raise AppError(
            code="FORBIDDEN",
            message="Only students can open assignment tasks.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if ":" not in payload.task:
        raise AppError(
            code="INVALID_TASK",
            message="Task identifier must use '<assignmentId>:<index>' format.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    assignment_ref, idx_str = payload.task.rsplit(":", 1)
    if not idx_str.isdigit():
        raise AppError(
            code="INVALID_TASK",
            message="Question index must be a non-negative integer.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    question_index = int(idx_str)

    assignment = db.scalar(
        select(Assignment).where(Assignment.public_id == assignment_ref.strip())
    )
    if assignment is None and assignment_ref.strip().isdigit():
        assignment = db.get(Assignment, int(assignment_ref.strip()))
    if assignment is None or assignment.status != "published":
        raise AppError(
            code="FORBIDDEN",
            message="Assignment is unavailable or not published.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    try:
        student_id = int(user.user_id)
    except ValueError as exc:
        raise AppError(
            code="INVALID_USER",
            message="Authenticated user ID is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    membership = db.scalar(
        select(Membership).where(
            Membership.class_id == assignment.class_id,
            Membership.student_id == student_id,
        )
    )
    if membership is None:
        raise AppError(
            code="FORBIDDEN",
            message="You must join this class to access its assignments.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    questions = list(
        db.scalars(
            select(Question)
            .where(Question.assignment_id == assignment.id)
            .order_by(Question.id.asc())
        ).all()
    )
    if question_index < 0 or question_index >= len(questions):
        raise AppError(
            code="QUESTION_NOT_FOUND",
            message="Question not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    question = questions[question_index]

    existing = db.scalar(
        select(Attempt)
        .where(
            Attempt.student_id == student_id,
            Attempt.mode == "assignment",
            Attempt.assignment_id == assignment.id,
            Attempt.question_id == question.id,
        )
        .order_by(Attempt.updated_at.desc(), Attempt.id.desc())
    )
    if existing is not None:
        return await service.get_attempt(
            existing.public_id or str(existing.id), user.user_id
        )

    created = await service.create_attempt(
        user.user_id,
        AttemptCreateRequest(
            mode="class",
            classId=str(assignment.class_id),
            assignmentId=assignment.public_id or str(assignment.id),
            questionId=str(question.id),
            problemText=question.prompt,
            equations=[question.prompt],
            lines=[],
            language=user.language or "en",
        ),
    )
    return await service.confirm_attempt(
        created.id,
        user.user_id,
        AttemptConfirmRequest(
            problemText=question.prompt,
            equations=[question.prompt],
            lines=[],
            language=user.language or "en",
        ),
    )


@router.get("/{attempt_id}", response_model=AttemptSummary)
async def get_attempt(
    attempt_id: str = Path(..., min_length=1, max_length=128),
    user: UserContext = Depends(get_current_user),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptSummary:
    """Resume an owned attempt."""
    return await service.get_attempt(attempt_id, user.user_id)


@router.patch("/{attempt_id}", response_model=AttemptSummary)
async def update_attempt(
    payload: AttemptUpdateRequest,
    attempt_id: str = Path(..., min_length=1, max_length=128),
    user: UserContext = Depends(get_current_user),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptSummary:
    """Save draft working or language preference for an owned attempt."""
    return await service.update_attempt(attempt_id, user.user_id, payload)


@router.post("/{attempt_id}/confirm", response_model=AttemptSummary)
async def confirm_attempt(
    payload: AttemptConfirmRequest,
    attempt_id: str = Path(..., min_length=1, max_length=128),
    user: UserContext = Depends(get_current_user),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptSummary:
    """Confirm or correct extracted problem, equations, and working before verification."""
    return await service.confirm_attempt(attempt_id, user.user_id, payload)


@router.post("/{attempt_id}/check", response_model=AttemptCheckResponse)
async def check_attempt(
    payload: AttemptCheckRequest,
    attempt_id: str = Path(..., min_length=1, max_length=128),
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptCheckResponse:
    """Verify confirmed numbered steps without leaking locked answers."""
    enforce_rate_limit(
        settings=settings,
        key=f"math_check:user:{user.user_id}",
        limit=settings.rate_limit_math_check_per_min,
        message="Too many step verification requests. Please pause briefly and try again.",
    )
    return await service.check_attempt(attempt_id, user.user_id, payload)


@router.post("/{attempt_id}/reveal", response_model=AttemptRevealResponse)
async def reveal_attempt(
    attempt_id: str = Path(..., min_length=1, max_length=128),
    user: UserContext = Depends(get_current_user),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptRevealResponse:
    """Explicitly reveal the answer only if server-side gating allows it."""
    return await service.reveal_attempt(attempt_id, user.user_id)


@router.post("/{attempt_id}/submit", response_model=AttemptSubmitResponse)
async def submit_attempt(
    attempt_id: str = Path(..., min_length=1, max_length=128),
    user: UserContext = Depends(get_current_user),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptSubmitResponse:
    """Submit an owned attempt for completion."""
    return await service.submit_attempt(attempt_id, user.user_id)
