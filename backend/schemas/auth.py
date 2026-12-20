"""Schemas for authentication, OAuth, 2-step verification, and user settings."""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.schemas.common import Language

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
OAuthProviderName = Literal["google", "facebook"]
ThemePreference = Literal["system", "light", "dark"]


class RegisterRequest(BaseModel):
    """Create a new student or teacher account."""

    name: str = Field(..., min_length=1, max_length=150)
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=256)
    role: Literal["student", "teacher"] = "student"
    inviteCode: str | None = Field(default=None, max_length=128)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name must not be empty.")
        return cleaned

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned


class LoginRequest(BaseModel):
    """Authenticate an existing account with email and password."""

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned


class AccountResponse(BaseModel):
    """Authenticated user profile returned by /api/me and auth endpoints."""

    id: str
    role: Literal["student", "teacher"]
    name: str
    language: Language | None = None
    email: str = ""
    emailVerified: bool = False
    twoStepEnabled: bool = False
    hasPassword: bool = True
    theme: ThemePreference = "system"
    reducedMotion: bool = False
    avatarUrl: str | None = None
    linkedProviders: list[OAuthProviderName] = Field(default_factory=list)


class TwoStepChallengeResponse(BaseModel):
    """Pending login challenge returned when email 2-step verification is active."""

    requiresTwoStep: Literal[True] = True
    maskedEmail: str
    expiresInSeconds: int
    resendCooldownSeconds: int


class AuthProvidersResponse(BaseModel):
    """Public capability flags indicating which auth and email providers are configured."""

    google: bool = False
    facebook: bool = False
    emailDelivery: bool = False


class UserPreferencesRequest(BaseModel):
    """Update authenticated user's profile and workspace preferences."""

    language: Language | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    theme: ThemePreference | None = None
    reducedMotion: bool | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name must not be empty.")
        return cleaned

    @model_validator(mode="after")
    def _require_any_field(self) -> "UserPreferencesRequest":
        if (
            self.language is None
            and self.name is None
            and self.theme is None
            and self.reducedMotion is None
        ):
            raise ValueError("Provide at least one profile or preference field to update.")
        return self


class PasswordChangeRequest(BaseModel):
    """Update or set local password while protecting active session."""

    currentPassword: str | None = Field(default=None, max_length=256)
    newPassword: str = Field(..., min_length=8, max_length=256)
    revokeOtherSessions: bool = True


class ReauthRequest(BaseModel):
    """Re-verify password for recent authentication confirmation."""

    currentPassword: str = Field(..., min_length=1, max_length=256)


class TwoStepCodeRequest(BaseModel):
    """Submit a 6-digit email verification code."""

    code: str = Field(..., min_length=6, max_length=12)

    @field_validator("code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) != 6:
            raise ValueError("Enter the 6-digit verification code.")
        return digits


class TwoStepToggleConfirmRequest(BaseModel):
    """Confirm enabling or disabling email 2-step verification via OTP challenge."""

    challengeId: str = Field(..., min_length=6, max_length=64)
    code: str = Field(..., min_length=6, max_length=12)

    @field_validator("code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) != 6:
            raise ValueError("Enter the 6-digit verification code.")
        return digits


class TwoStepToggleStartRequest(BaseModel):
    """Optional password confirmation to start enabling or disabling 2-step verification."""

    currentPassword: str | None = Field(default=None, max_length=256)


class TwoStepToggleStartResponse(BaseModel):
    """Server-created challenge awaiting 6-digit email code confirmation."""

    challengeId: str
    maskedEmail: str
    expiresInSeconds: int
    resendCooldownSeconds: int


class TwoStepResendRequest(BaseModel):
    """Request a fresh code for an existing settings 2FA challenge."""

    challengeId: str = Field(..., min_length=6, max_length=64)
