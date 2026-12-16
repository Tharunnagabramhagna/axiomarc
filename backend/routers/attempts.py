"""Attempt lifecycle, confirmation, step checking, reveal, and submission router."""

from fastapi import APIRouter, Depends, Path, status

from backend.dependencies import UserContext, get_attempt_service, get_current_user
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
from backend.services.attempt_service import AttemptService

router = APIRouter(prefix="/attempts", tags=["attempts"])


@router.post("", response_model=AttemptSummary, status_code=status.HTTP_201_CREATED)
async def create_attempt(
    payload: AttemptCreateRequest,
    user: UserContext = Depends(get_current_user),
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptSummary:
    """Start a new class or private practice attempt awaiting confirmation."""
    return await service.create_attempt(user.user_id, payload)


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
    service: AttemptService = Depends(get_attempt_service),
) -> AttemptCheckResponse:
    """Verify confirmed numbered steps without leaking locked answers."""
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
