"""Teacher class misconception insights router."""

from fastapi import APIRouter, Depends, Path, Query

from backend.dependencies import UserContext, get_current_user, get_insights_service
from backend.schemas.common import Language
from backend.schemas.insights import ClassInsightsResponse
from backend.services.insights_service import InsightsService

router = APIRouter(prefix="/classes", tags=["insights"])


@router.get("/{class_id}/insights", response_model=ClassInsightsResponse)
async def get_class_insights(
    class_id: str = Path(..., min_length=1, max_length=128),
    assignmentId: str | None = Query(default=None, min_length=1, max_length=128),
    language: Language = Query(default="en"),
    user: UserContext = Depends(get_current_user),
    service: InsightsService = Depends(get_insights_service),
) -> ClassInsightsResponse:
    """Return aggregate-only misconception counts excluding Private Practice."""
    return await service.get_class_insights(
        class_id=class_id,
        actor_id=user.user_id,
        actor_role=user.role,
        assignment_id=assignmentId,
        language=language,
    )
