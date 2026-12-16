"""Teacher class misconception insights service with authorization and suppression."""

from fastapi import status

from backend.core.errors import AppError
from backend.schemas.common import Language
from backend.schemas.insights import ClassInsightsResponse, MisconceptionCount
from backend.services.attempt_repository import InsightsRepository
from backend.services.localization import translate_category

DEFAULT_SMALL_GROUP_THRESHOLD = 3


class InsightsService:
    """Provides aggregate-only class misconception counts excluding Private Practice."""

    def __init__(
        self,
        repository: InsightsRepository,
        small_group_threshold: int = DEFAULT_SMALL_GROUP_THRESHOLD,
    ) -> None:
        self._repo = repository
        self._threshold = small_group_threshold

    async def get_class_insights(
        self,
        *,
        class_id: str,
        actor_id: str,
        actor_role: str,
        assignment_id: str | None = None,
        language: Language = "en",
    ) -> ClassInsightsResponse:
        """Return distinct-student misconception counts excluding Private Practice."""
        if actor_role != "teacher":
            raise AppError(
                code="FORBIDDEN",
                message="Only teachers can view class misconception insights.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        owner_id = await self._repo.get_class_owner(class_id)
        if owner_id is None:
            raise AppError(
                code="CLASS_NOT_FOUND",
                message="Class not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if owner_id != actor_id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not have permission to view insights for this class.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        raw_counts = await self._repo.get_distinct_student_misconception_counts(
            class_id=class_id,
            assignment_id=assignment_id,
        )

        items: list[MisconceptionCount] = []
        for category, distinct_students in raw_counts.items():
            suppressed = 0 < distinct_students < self._threshold
            items.append(
                MisconceptionCount(
                    category=category,
                    categoryLabel=translate_category(category, language),
                    studentCount=0 if suppressed else distinct_students,
                    suppressed=suppressed,
                )
            )

        return ClassInsightsResponse(
            classId=class_id,
            assignmentId=assignment_id,
            counts=items,
            excludesPrivatePractice=True,
            smallGroupThreshold=self._threshold,
        )
