"""Tutor photo extraction service using Google Gemini Developer API (google-genai)."""

import asyncio
from collections import OrderedDict
import hashlib
import json
import logging
from typing import Any, Callable, Literal

from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel, ValidationError

from backend.core.config import Settings
from backend.schemas.tutor import (
    ExtractedLine,
    GeminiExtractionPayload,
    TutorExtractResponse,
    UncertainSpan,
)

logger = logging.getLogger("axiomarc.tutor")

_EXTRACTION_PROMPT = (
    "You are a strict math OCR transcription engine. Transcribe ONLY what is visibly written "
    "in the image, preserving every handwritten line verbatim.\n"
    "Rules:\n"
    "1. Extract the original problem statement or starting equation into problemText.\n"
    "2. Extract the starting equation(s) of the problem into equations.\n"
    "3. Transcribe EVERY handwritten line in exact top-to-bottom order as separate entries in "
    "lineItems (with source id 'line-1', 'line-2', ... and exact original text) AND lines. "
    "NEVER combine multiple lines or the whole page into one line. Keep boxed final answers or "
    "conclusions (such as '∴ x = 4' and a boxed 'x = 4' below it) as separate lines in order.\n"
    "4. Preserve mathematical notation faithfully: signs (+, -, ±), exponents (x^2 or x²), "
    "fractions (8/2), radicals (√), parentheses, and prefixes like '∴'.\n"
    "5. If ANY minus sign, exponent, fraction, radical, digit, or ± is blurry, smudged, or "
    "uncertain, set uncertain=true on that lineItem, list the uncertain symbols in "
    "uncertainSymbols, explain briefly in reason, and add a matching entry in uncertainSpans "
    "(1-indexed line, text, reason).\n"
    "6. Set readable=false if the image is too blurry, dark, cropped, or illegible to transcribe "
    "reliably, and set confidence to high, medium, or low. Never invent missing lines.\n"
    "7. STRICTLY DO NOT solve the problem, DO NOT rewrite or silently correct student mistakes, "
    "DO NOT simplify expressions, DO NOT grade the work, and DO NOT generate hints.\n"
    "Return valid JSON matching the schema."
)

_MAX_CACHE_ENTRIES = 64


class _WireUncertainSpan(BaseModel):
    line: int
    text: str
    reason: str | None = None


class _WireExtractedLine(BaseModel):
    id: str
    lineNumber: int
    text: str
    uncertain: bool = False
    uncertainSymbols: list[str] = []
    reason: str | None = None


class _WireExtractionSchema(BaseModel):
    problemText: str
    equations: list[str]
    lines: list[str]
    lineItems: list[_WireExtractedLine]
    uncertainSpans: list[_WireUncertainSpan]
    readable: bool
    confidence: Literal["high", "medium", "low"]


def _reconcile_lines_and_spans(
    validated: GeminiExtractionPayload,
) -> tuple[list[ExtractedLine], list[str], list[UncertainSpan]]:
    """Synchronize per-line items, string lines, and uncertain spans with 1-indexed IDs."""
    spans = list(validated.uncertainSpans)
    raw_items = list(validated.lineItems)

    # Build ordered line texts from lineItems if lines was omitted, else prefer lines.
    if validated.lines:
        ordered_texts = list(validated.lines)
    elif raw_items:
        ordered_texts = []
        for item in raw_items:
            for part in item.text.splitlines():
                cleaned = part.strip()
                if cleaned:
                    ordered_texts.append(cleaned)
    else:
        ordered_texts = []

    span_by_line: dict[int, list[UncertainSpan]] = {}
    for span in spans:
        span_by_line.setdefault(span.line, []).append(span)

    items_by_num: dict[int, ExtractedLine] = {}
    for idx, item in enumerate(raw_items, start=1):
        items_by_num.setdefault(item.lineNumber or idx, item)

    reconciled_items: list[ExtractedLine] = []
    seen_ids: set[str] = set()
    for idx, text in enumerate(ordered_texts, start=1):
        existing = items_by_num.get(idx)
        candidate_id = existing.id if existing and existing.id not in seen_ids else f"line-{idx}"
        seen_ids.add(candidate_id)

        matching_spans = span_by_line.get(idx, [])
        symbols: list[str] = list(existing.uncertainSymbols) if existing else []
        for sp in matching_spans:
            if sp.text not in symbols:
                symbols.append(sp.text)

        reason = existing.reason if existing and existing.reason else None
        if not reason:
            for sp in matching_spans:
                if sp.reason:
                    reason = sp.reason
                    break

        is_uncertain = bool((existing and existing.uncertain) or matching_spans or symbols)
        reconciled_items.append(
            ExtractedLine(
                id=candidate_id,
                lineNumber=idx,
                text=text,
                uncertain=is_uncertain,
                uncertainSymbols=symbols,
                reason=reason,
            )
        )
        if is_uncertain and not matching_spans:
            spans.append(
                UncertainSpan(
                    line=idx,
                    text=symbols[0] if symbols else text[:200],
                    reason=reason,
                )
            )

    return reconciled_items, ordered_texts, spans


def _unavailable_response(reason: str) -> TutorExtractResponse:
    """Return a typed extraction-unavailable response permitting manual entry."""
    return TutorExtractResponse(
        extractionStatus="unavailable",
        manualEntryAllowed=True,
        requiresConfirmation=True,
        problemText="",
        equations=[],
        lines=[],
        lineItems=[],
        uncertainSpans=[],
        readable=False,
        confidence="low",
        fallbackReason=reason,
    )


def _is_quota_error(exc: APIError) -> bool:
    code = getattr(exc, "code", None)
    status_str = str(getattr(exc, "status", "") or "").upper()
    message = str(exc).lower()
    return code == 429 or "RESOURCE_EXHAUSTED" in status_str or "quota" in message or "rate limit" in message


def _is_timeout_error(exc: APIError) -> bool:
    code = getattr(exc, "code", None)
    status_str = str(getattr(exc, "status", "") or "").upper()
    message = str(exc).lower()
    return code in (408, 504) or "DEADLINE_EXCEEDED" in status_str or "timeout" in message


def _is_unavailable_error(exc: APIError) -> bool:
    code = getattr(exc, "code", None)
    status_str = str(getattr(exc, "status", "") or "").upper()
    message = str(exc).lower()
    return (
        code == 503
        or "UNAVAILABLE" in status_str
        or "no capacity" in message
        or "service unavailable" in message
    )


class TutorService:
    """Handles photo-to-text extraction via server-side Gemini configuration."""

    def __init__(
        self,
        settings: Settings,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._settings = settings
        self._client_factory = client_factory or self._default_client_factory
        self._cache: OrderedDict[str, TutorExtractResponse] = OrderedDict()

    def _default_client_factory(self, api_key: str) -> genai.Client:
        timeout_ms = max(1000, int(self._settings.gemini_timeout_seconds * 1000))
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    def _invoke_gemini_sync(self, image_bytes: bytes, mime_type: str) -> str:
        """Perform a single bounded generate_content call (no retries)."""
        assert self._settings.gemini_api_key is not None
        client = self._client_factory(self._settings.gemini_api_key.get_secret_value())
        response = client.models.generate_content(
            model=self._settings.gemini_model,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                _EXTRACTION_PROMPT,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_WireExtractionSchema,
                temperature=0.0,
            ),
        )
        return getattr(response, "text", "") or ""

    def _parse_and_validate(self, raw_text: str) -> TutorExtractResponse:
        """Strictly parse and validate model JSON; never trust raw output."""
        if not raw_text.strip():
            logger.warning("Gemini returned an empty extraction payload.")
            return _unavailable_response("malformed_response")

        try:
            parsed = json.loads(raw_text)
            validated = GeminiExtractionPayload.model_validate(parsed)
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.warning("Malformed Gemini extraction payload: %s", type(exc).__name__)
            return _unavailable_response("malformed_response")

        line_items, lines, uncertain_spans = _reconcile_lines_and_spans(validated)
        has_content = bool(
            validated.problemText.strip() or validated.equations or lines
        )

        if not validated.readable or not has_content:
            return TutorExtractResponse(
                extractionStatus="unreadable",
                manualEntryAllowed=True,
                requiresConfirmation=True,
                problemText=validated.problemText,
                equations=validated.equations,
                lines=lines,
                lineItems=line_items,
                uncertainSpans=uncertain_spans,
                readable=False,
                confidence=validated.confidence if not validated.readable else "low",
                fallbackReason="unreadable",
            )

        return TutorExtractResponse(
            extractionStatus="extracted",
            manualEntryAllowed=True,
            requiresConfirmation=True,
            problemText=validated.problemText,
            equations=validated.equations,
            lines=lines,
            lineItems=line_items,
            uncertainSpans=uncertain_spans,
            readable=True,
            confidence=validated.confidence,
            fallbackReason=None,
        )

    async def extract_from_image(
        self,
        *,
        filename: str | None,
        content_type: str | None,
        image_bytes: bytes,
    ) -> TutorExtractResponse:
        """Extract problem text, equations, steps, and uncertain spans from one image."""
        _ = filename
        if not self._settings.has_gemini_key():
            logger.warning("Gemini extraction requested without GEMINI_API_KEY configured.")
            return _unavailable_response("missing_api_key")

        image_hash = hashlib.sha256(image_bytes).hexdigest()
        if image_hash in self._cache:
            self._cache.move_to_end(image_hash)
            return self._cache[image_hash]

        mime_type = (content_type or "image/jpeg").lower()
        if mime_type == "image/jpg":
            mime_type = "image/jpeg"

        try:
            raw_text = await asyncio.wait_for(
                asyncio.to_thread(self._invoke_gemini_sync, image_bytes, mime_type),
                timeout=self._settings.gemini_timeout_seconds,
            )
        except (asyncio.TimeoutError, TimeoutError):
            logger.warning("Gemini extraction timed out.")
            return _unavailable_response("timeout")
        except APIError as exc:
            if _is_quota_error(exc):
                logger.warning("Gemini extraction quota/rate-limit error.")
                return _unavailable_response("quota_exceeded")
            if _is_timeout_error(exc):
                logger.warning("Gemini API deadline exceeded.")
                return _unavailable_response("timeout")
            if _is_unavailable_error(exc):
                logger.warning("Gemini service unavailable (503/capacity).")
                return _unavailable_response("service_unavailable")
            code = getattr(exc, "code", None)
            status_str = getattr(exc, "status", None)
            logger.warning(
                "Gemini API error: code=%s status=%s message=%s",
                code,
                status_str,
                str(exc)[:200],
            )
            if code in (401, 403):
                return _unavailable_response("invalid_api_key")
            return _unavailable_response("api_error")
        except Exception as exc:
            logger.warning(
                "Unexpected Gemini extraction error: %s: %s",
                type(exc).__name__,
                str(exc)[:200],
            )
            return _unavailable_response("api_error")

        result = self._parse_and_validate(raw_text)
        if result.extractionStatus == "extracted":
            self._cache[image_hash] = result
            if len(self._cache) > _MAX_CACHE_ENTRIES:
                self._cache.popitem(last=False)
        return result
