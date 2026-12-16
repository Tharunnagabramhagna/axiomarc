"""Health check router."""

from fastapi import APIRouter, Depends

from backend.core.config import Settings
from backend.dependencies import get_app_settings
from backend.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(settings: Settings = Depends(get_app_settings)) -> HealthResponse:
    """Return service liveness without leaking secrets."""
    return HealthResponse(
        status="ok",
        service="axiomarc-backend",
        environment=settings.app_env,
        geminiConfigured=settings.has_gemini_key(),
        geminiModel=settings.gemini_model,
    )
