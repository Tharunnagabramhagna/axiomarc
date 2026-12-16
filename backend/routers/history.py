"""Student attempt history router."""

from fastapi import APIRouter, Depends, Query

from backend.dependencies import UserContext, get_attempt_service, get_current_user
from backend.schemas.history import HistoryMode, HistoryResponse
from backend.services.attempt_service import AttemptService

router = APIRouter(tags=["history"])


@router.get("/history", response_model=HistoryResponse)
async def get_history(
    mode: HistoryMode = Query(default="class"),
    user: UserContext = Depends(get_current_user),
    service: AttemptService = Depends(get_attempt_service),
) -> HistoryResponse:
    """List owned attempts separated by class or private practice mode."""
    return await service.list_history(user.user_id, mode)
