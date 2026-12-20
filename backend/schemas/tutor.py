"""Schemas for photo-to-text extraction (POST /api/tutor/extract)."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

ExtractionStatus = Literal["extracted", "unreadable", "unavailable"]
ExtractionConfidence = Literal["high", "medium", "low"]


class UncertainSpan(BaseModel):
    """Character or line span flagged as low-confidence during multimodal image analysis."""

    line: int = Field(default=1, ge=1)
    text: str = Field(..., min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("line", mode="before")
    @classmethod
    def _clamp_line(cls, value: object) -> int:
        if isinstance(value, int) and value < 1:
            return 1
        return value  # type: ignore[return-value]

    @field_validator("text", mode="before")
    @classmethod
    def _trim_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()[:200]
        return value

    @field_validator("reason", mode="before")
    @classmethod
    def _trim_reason(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()[:200]
            return cleaned or None
        return value


class ExtractedLine(BaseModel):
    """Structured per-line mathematical transcription with source ID and uncertainty flags."""

    id: str = Field(..., min_length=1, max_length=64)
    lineNumber: int = Field(..., ge=1)
    text: str = Field(..., min_length=1, max_length=400)
    uncertain: bool = False
    uncertainSymbols: list[str] = Field(default_factory=list, max_length=20)
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("id", "text", mode="before")
    @classmethod
    def _strip_required(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("uncertainSymbols", mode="before")
    @classmethod
    def _clean_symbols(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [item.strip()[:40] for item in value if isinstance(item, str) and item.strip()][:20]

    @field_validator("reason", mode="before")
    @classmethod
    def _clean_reason(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()[:200]
            return cleaned or None
        return value


class GeminiExtractionPayload(BaseModel):
    """Strict schema for validating raw Gemini JSON output before use."""

    problemText: str = Field(default="", max_length=4000)
    equations: list[str] = Field(default_factory=list, max_length=100)
    lines: list[str] = Field(default_factory=list, max_length=100)
    lineItems: list[ExtractedLine] = Field(default_factory=list, max_length=100)
    uncertainSpans: list[UncertainSpan] = Field(default_factory=list, max_length=50)
    readable: bool = True
    confidence: ExtractionConfidence = "high"

    @field_validator("problemText", mode="before")
    @classmethod
    def _clamp_problem_text(cls, value: object) -> str:
        if isinstance(value, str):
            return value.strip()[:4000]
        return "" if value is None else str(value)[:4000]

    @field_validator("equations", "lines", mode="before")
    @classmethod
    def _clean_string_list(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            raise ValueError("Expected a list of strings.")
        result: list[str] = []
        for item in value:
            if not isinstance(item, str):
                continue
            for part in item.splitlines():
                cleaned = part.strip()
                if cleaned:
                    result.append(cleaned)
        return result[:100]

    @field_validator("lineItems", mode="before")
    @classmethod
    def _clean_line_items(cls, value: object) -> object:
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        cleaned = []
        for idx, item in enumerate(value, start=1):
            if not isinstance(item, dict):
                continue
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            item_id = str(item.get("id", "")).strip() or f"line-{idx}"
            line_num = item.get("lineNumber", idx)
            if not isinstance(line_num, int) or line_num < 1:
                line_num = idx
            cleaned.append(
                {
                    "id": item_id[:64],
                    "lineNumber": line_num,
                    "text": text[:400],
                    "uncertain": bool(item.get("uncertain", False)),
                    "uncertainSymbols": item.get("uncertainSymbols") or [],
                    "reason": item.get("reason"),
                }
            )
        return cleaned[:100]

    @field_validator("uncertainSpans", mode="before")
    @classmethod
    def _clean_uncertain_spans(cls, value: object) -> object:
        if not isinstance(value, list):
            return value
        cleaned = []
        for item in value:
            if isinstance(item, dict) and str(item.get("text", "")).strip():
                cleaned.append(item)
        return cleaned[:50]


class TutorExtractResponse(BaseModel):
    """Structured extraction result returned for student/teacher confirmation."""

    extractionStatus: ExtractionStatus = "extracted"
    manualEntryAllowed: bool = True
    requiresConfirmation: bool = True
    problemText: str = ""
    equations: list[str] = Field(default_factory=list)
    lines: list[str] = Field(default_factory=list)
    lineItems: list[ExtractedLine] = Field(default_factory=list)
    uncertainSpans: list[UncertainSpan] = Field(default_factory=list)
    readable: bool = True
    confidence: ExtractionConfidence = "high"
    fallbackReason: str | None = None
