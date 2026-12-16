"""Schemas for photo-to-text extraction (POST /api/tutor/extract)."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

ExtractionStatus = Literal["extracted", "unreadable", "unavailable"]
ExtractionConfidence = Literal["high", "medium", "low"]


class UncertainSpan(BaseModel):
    """Character or line span flagged as low-confidence during OCR."""

    line: int = Field(..., ge=1)
    text: str = Field(..., min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=200)


class GeminiExtractionPayload(BaseModel):
    """Strict schema for validating raw Gemini JSON output before use."""

    problemText: str = Field(default="", max_length=4000)
    equations: list[str] = Field(default_factory=list, max_length=50)
    lines: list[str] = Field(default_factory=list, max_length=50)
    uncertainSpans: list[UncertainSpan] = Field(default_factory=list, max_length=50)
    readable: bool = True
    confidence: ExtractionConfidence = "high"

    @field_validator("equations", "lines", mode="before")
    @classmethod
    def _clean_string_list(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            raise ValueError("Expected a list of strings.")
        return [item.strip() for item in value if isinstance(item, str) and item.strip()]


class TutorExtractResponse(BaseModel):
    """Structured extraction result returned for student/teacher confirmation."""

    extractionStatus: ExtractionStatus = "extracted"
    manualEntryAllowed: bool = True
    requiresConfirmation: bool = True
    problemText: str = ""
    equations: list[str] = Field(default_factory=list)
    lines: list[str] = Field(default_factory=list)
    uncertainSpans: list[UncertainSpan] = Field(default_factory=list)
    readable: bool = True
    confidence: ExtractionConfidence = "high"
    fallbackReason: str | None = None
