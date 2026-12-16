"""Schemas for authentication, session inspection, and user preferences."""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from backend.schemas.common import Language

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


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


class UserPreferencesRequest(BaseModel):
    """Update user language preference."""

    language: Language
