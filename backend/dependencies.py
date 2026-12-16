"""FastAPI dependency providers for settings, user context, repositories, and services."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from fastapi import Depends, Header

from backend.core.config import Settings, get_settings
from backend.services.attempt_repository import AttemptRepository, InsightsRepository
from backend.services.attempt_service import AttemptService
from backend.services.in_memory_repository import InMemoryAttemptRepository
from backend.services.insights_service import InsightsService
from backend.services.tutor_service import TutorService


@dataclass(frozen=True)
class UserContext:
    """Authenticated actor resolved from session/auth layer."""

    user_id: str
    role: Literal["student", "teacher"] = "student"


def get_app_settings() -> Settings:
    """Provide cached server-side application settings."""
    return get_settings()


async def get_current_user(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
) -> UserContext:
    """Resolve current user context (replaced by HttpOnly session lookup when auth is wired)."""
    user_id = x_user_id.strip() if x_user_id and x_user_id.strip() else "student-local"
    role: Literal["student", "teacher"] = "teacher" if x_user_role == "teacher" else "student"
    return UserContext(user_id=user_id, role=role)


@lru_cache
def get_attempt_repository() -> AttemptRepository:
    """Provide the attempt repository (in-memory until database/ is integrated)."""
    return InMemoryAttemptRepository()


def get_insights_repository(
    attempt_repo: AttemptRepository = Depends(get_attempt_repository),
) -> InsightsRepository:
    """Provide the insights repository (in-memory until database/ is integrated)."""
    return attempt_repo  # type: ignore[return-value]


def get_tutor_service(
    settings: Settings = Depends(get_app_settings),
) -> TutorService:
    """Provide TutorService configured with server-side Gemini settings."""
    return TutorService(settings=settings)


def get_attempt_service(
    repository: AttemptRepository = Depends(get_attempt_repository),
    insights_repository: InsightsRepository = Depends(get_insights_repository),
) -> AttemptService:
    """Provide AttemptService wired to the active AttemptRepository and InsightsRepository."""
    return AttemptService(
        repository=repository,
        insights_repository=insights_repository,
    )


def get_insights_service(
    repository: InsightsRepository = Depends(get_insights_repository),
) -> InsightsService:
    """Provide InsightsService wired to the active InsightsRepository."""
    return InsightsService(repository=repository)
