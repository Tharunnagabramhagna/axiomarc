"""Shared schema types for health checks, localization, and error payloads."""

from typing import Any, Literal

from pydantic import BaseModel, Field

Language = Literal["en", "hi"]


class HealthResponse(BaseModel):
    """Response for GET /api/health without exposing secrets."""

    status: Literal["ok"] = "ok"
    service: str = "axiomarc-backend"
    environment: str
    geminiConfigured: bool
    geminiModel: str


class ErrorDetail(BaseModel):
    """Structured field-level validation or error detail."""

    loc: list[str] = Field(default_factory=list)
    msg: str
    type: str


class ErrorBody(BaseModel):
    """Standardized error envelope body."""

    code: str
    message: str
    details: list[ErrorDetail | dict[str, Any]] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    """Top-level consistent error response."""

    error: ErrorBody
