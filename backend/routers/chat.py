"""Intent-aware AI Tutor conversation and personal practice analytics endpoints."""

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.orm import Session

from backend.core.config import Settings
from backend.core.errors import AppError
from backend.core.rate_limit import enforce_rate_limit
from backend.dependencies import (
    UserContext,
    get_app_settings,
    get_attempt_repository,
    get_current_user,
    get_db_session,
    get_tutor_service,
)
from backend.schemas.chat import (
    ChatConversationDetail,
    ChatConversationSummary,
    ChatMessageCreateRequest,
    ChatTurnResponse,
    PersonalPracticeAnalyticsResponse,
)
from backend.services.ai_chat_service import AIChatService
from backend.services.attempt_repository import AttemptRepository
from backend.services.practice_analytics_service import compute_personal_practice_analytics
from backend.services.tutor_service import TutorService

router = APIRouter(tags=["ai-tutor-chat"])


def _actor_pk(user: UserContext) -> int:
    try:
        return int(user.user_id)
    except ValueError as exc:
        raise AppError(
            code="INVALID_USER",
            message="Authenticated user ID is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


@router.get("/tutor/conversations", response_model=list[ChatConversationSummary])
def list_tutor_conversations(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    tutor_service: TutorService = Depends(get_tutor_service),
    attempt_repo: AttemptRepository = Depends(get_attempt_repository),
) -> list[ChatConversationSummary]:
    """List persisted AI Tutor conversations belonging strictly to the current user."""
    svc = AIChatService(tutor_service=tutor_service, attempt_repo=attempt_repo)
    return svc.list_conversations(db, owner_id=_actor_pk(user))


@router.get(
    "/tutor/conversations/{conversation_id}",
    response_model=ChatConversationDetail,
)
def get_tutor_conversation(
    conversation_id: str = Path(..., min_length=1, max_length=64),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    tutor_service: TutorService = Depends(get_tutor_service),
    attempt_repo: AttemptRepository = Depends(get_attempt_repository),
) -> ChatConversationDetail:
    """Fetch full ordered history for a single user-owned AI Tutor conversation."""
    svc = AIChatService(tutor_service=tutor_service, attempt_repo=attempt_repo)
    return svc.get_conversation(
        db, conversation_id=conversation_id, owner_id=_actor_pk(user)
    )


@router.post("/tutor/chat", response_model=ChatTurnResponse)
async def post_tutor_chat_message(
    payload: ChatMessageCreateRequest,
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
    tutor_service: TutorService = Depends(get_tutor_service),
    attempt_repo: AttemptRepository = Depends(get_attempt_repository),
) -> ChatTurnResponse:
    """Send a question or working lines to the intent-aware AI Tutor."""
    enforce_rate_limit(
        settings=settings,
        key=f"ai_chat:user:{user.user_id}",
        limit=settings.rate_limit_ai_chat_per_min,
        message="Too many tutor messages sent in a short time. Wait a moment and try again.",
    )
    svc = AIChatService(tutor_service=tutor_service, attempt_repo=attempt_repo)
    return await svc.handle_message(db, owner_id=_actor_pk(user), payload=payload)


@router.get(
    "/practice/analytics",
    response_model=PersonalPracticeAnalyticsResponse,
)
def get_personal_practice_analytics(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> PersonalPracticeAnalyticsResponse:
    """Return strictly isolated personal practice metrics for the authenticated teacher or student."""
    return compute_personal_practice_analytics(
        db,
        user_id=_actor_pk(user),
        language=user.language or "en",
    )


@router.get(
    "/teacher/practice/analytics",
    response_model=PersonalPracticeAnalyticsResponse,
)
def get_teacher_personal_practice_analytics(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> PersonalPracticeAnalyticsResponse:
    """Return personal practice metrics for the authenticated teacher (never includes student classroom data)."""
    if user.role != "teacher":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Teacher account required for this endpoint.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return compute_personal_practice_analytics(
        db,
        user_id=_actor_pk(user),
        language=user.language or "en",
    )
