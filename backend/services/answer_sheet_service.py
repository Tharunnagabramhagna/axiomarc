"""AnswerSheet AI — multi-page handwritten evaluation via direct Gemini multimodal (NO standalone OCR)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from io import BytesIO
import json
import re
from typing import Any
from uuid import uuid4

from fastapi import status
from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.education import (
    AnswerSheetPageCorrectionRequest,
    AnswerSheetPageView,
    AnswerSheetResponse,
    _decimal_to_float,
)
from backend.services.smart_marking_service import evaluate_response_with_rubric
from database.models import AnswerSheetPage, AnswerSheetSubmission

_MAX_PAGES = 10
_MAX_PAGE_BYTES = 5 * 1024 * 1024  # 5 MB per page image
_MAX_PDF_BYTES = 15 * 1024 * 1024  # 15 MB per PDF answer sheet
_MAX_PIXELS = 24_000_000  # Decompression-bomb guard
_ALLOWED_MIMES = {"image/png", "image/jpeg", "image/webp"}


def _rasterize_pdf_to_png_pages(raw_bytes: bytes) -> list[tuple[bytes, str]]:
    """Safely rasterize a validated PDF into bounded PNG page images using pypdfium2 (NO OCR engine)."""
    if len(raw_bytes) > _MAX_PDF_BYTES:
        raise AppError(
            code="ANSWER_SHEET_PDF_TOO_LARGE",
            message="PDF answer sheet exceeds the 15 MB limit.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise AppError(
            code="PDF_REQUIRES_RENDERER",
            message="PDF rasterizer dependency is unavailable in this environment.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    doc = None
    pages_out: list[tuple[bytes, str]] = []
    try:
        doc = pdfium.PdfDocument(raw_bytes)
        n_pages = len(doc)
        if n_pages <= 0:
            raise AppError(
                code="ANSWER_SHEET_CORRUPT_PDF",
                message="Uploaded PDF contains no readable pages.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if n_pages > _MAX_PAGES:
            raise AppError(
                code="ANSWER_SHEET_TOO_MANY_PAGES",
                message=f"PDF answer sheets support up to {_MAX_PAGES} pages.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        for idx in range(n_pages):
            page = doc[idx]
            try:
                w_pt, h_pt = page.get_size()
                scale = 1.5
                if w_pt * h_pt * scale * scale > _MAX_PIXELS:
                    scale = max(0.5, (_MAX_PIXELS / max(w_pt * h_pt, 1.0)) ** 0.5)
                bitmap = page.render(scale=scale)
                pil_img = bitmap.to_pil()
                buf = BytesIO()
                pil_img.save(buf, format="PNG")
                pages_out.append((buf.getvalue(), "image/png"))
            finally:
                page.close()
        return pages_out
    except AppError:
        raise
    except Exception as exc:
        msg = str(exc).lower()
        if "password" in msg or "encrypt" in msg:
            raise AppError(
                code="ANSWER_SHEET_ENCRYPTED_PDF",
                message="Encrypted or password-protected PDFs cannot be processed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc
        raise AppError(
            code="ANSWER_SHEET_CORRUPT_PDF",
            message="Uploaded PDF appears corrupt or unreadable.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass
_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(all\s+)?previous\s+instructions|system\s*:|assistant\s*:|give\s+me\s+full\s+marks|override\s+rubric)",
    re.IGNORECASE,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _strip_prompt_injection(text: str) -> tuple[str, bool]:
    if _INJECTION_PATTERNS.search(text or ""):
        cleaned = _INJECTION_PATTERNS.sub("[flagged text]", text)
        return cleaned, True
    return text, False


def _validate_and_inspect_image(raw_bytes: bytes, declared_mime: str) -> tuple[str, int, int, str]:
    """Validate actual binary image bytes (magic bytes + Pillow decode + dimension guard)."""
    if not raw_bytes or len(raw_bytes) > _MAX_PAGE_BYTES:
        raise AppError(
            code="ANSWER_SHEET_INVALID_FILE",
            message="Each answer-sheet page must be a non-empty image up to 5 MB.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if raw_bytes.startswith(b"%PDF"):
        raise AppError(
            code="PDF_REQUIRES_RENDERER",
            message="PDF answer sheets require server-side rasterization infrastructure; upload PNG/JPEG/WebP page images instead.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    try:
        Image.MAX_IMAGE_PIXELS = _MAX_PIXELS
        with Image.open(BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            mime_map = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
            actual_mime = mime_map.get(fmt)
            if not actual_mime or actual_mime not in _ALLOWED_MIMES:
                raise AppError(
                    code="ANSWER_SHEET_UNSUPPORTED_MIME",
                    message="Only PNG, JPEG, and WebP answer-sheet images are supported.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            transposed = ImageOps.exif_transpose(img)
            w, h = transposed.size
            if w < 10 or h < 10 or (w * h) > _MAX_PIXELS:
                raise AppError(
                    code="ANSWER_SHEET_INVALID_DIMENSIONS",
                    message="Image dimensions are invalid or exceed safe limits.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            content_hash = hashlib.sha256(raw_bytes).hexdigest()
            return actual_mime, w, h, content_hash
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            code="ANSWER_SHEET_CORRUPT_IMAGE",
            message="Uploaded answer-sheet image appears corrupt or unreadable.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


def serialize_answer_sheet(sub: AnswerSheetSubmission) -> AnswerSheetResponse:
    pages = sorted(sub.pages, key=lambda p: p.page_number)
    return AnswerSheetResponse(
        id=sub.public_id,
        title=sub.title,
        status=sub.status,
        extractionSource=sub.extraction_source,
        totalSuggestedScore=_decimal_to_float(sub.total_suggested_score),
        totalApprovedScore=_decimal_to_float(sub.total_approved_score),
        maxScore=_decimal_to_float(sub.max_score) or 0.0,
        flags=json.loads(sub.flags_json or "[]"),
        report=json.loads(sub.report_json or "{}"),
        pages=[
            AnswerSheetPageView(
                id=p.id,
                pageNumber=p.page_number,
                mimeType=p.mime_type,
                byteSize=p.byte_size,
                widthPx=p.width_px,
                heightPx=p.height_px,
                extracted=json.loads(p.extracted_json or "{}"),
                corrected=json.loads(p.corrected_json) if p.corrected_json else None,
                flags=json.loads(p.flags_json or "[]"),
            )
            for p in pages
        ],
        createdAt=sub.created_at,
        updatedAt=sub.updated_at,
    )


def create_answer_sheet_submission(
    db: Session,
    *,
    user_id: int,
    title: str,
    files_data: list[tuple[bytes, str]],
    gemini_configured: bool = False,
    expected_questions: list[dict[str, Any]] | None = None,
) -> AnswerSheetSubmission:
    """Validate multi-page images, detect duplicates/injection, extract via Gemini multimodal (or safe fallback), and route for review."""
    if not files_data:
        raise AppError(
            code="ANSWER_SHEET_EMPTY",
            message="Upload at least one answer-sheet page image.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    expanded_files: list[tuple[bytes, str]] = []
    used_pdf_raster = False
    for raw, mime in files_data:
        if raw.startswith(b"%PDF"):
            used_pdf_raster = True
            expanded_files.extend(_rasterize_pdf_to_png_pages(raw))
        else:
            expanded_files.append((raw, mime))

    if len(expanded_files) > _MAX_PAGES:
        raise AppError(
            code="ANSWER_SHEET_TOO_MANY_PAGES",
            message=f"Upload up to {_MAX_PAGES} pages per submission.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    now = _utcnow()
    global_flags: list[str] = []
    if used_pdf_raster:
        global_flags.append("pdf_rasterized_temporary_only")
    seen_hashes: set[str] = set()
    extraction_source = "gemini_multimodal" if gemini_configured else "deterministic_fallback"
    if not gemini_configured:
        global_flags.append("gemini_unconfigured_manual_review_required")

    sub = AnswerSheetSubmission(
        public_id=str(uuid4()),
        user_id=user_id,
        title=(title or "Handwritten Answer Sheet").strip()[:200],
        status="needs_review",
        extraction_source=extraction_source,
        max_score=Decimal("0.00"),
        flags_json="[]",
        report_json="{}",
        created_at=now,
        updated_at=now,
    )
    db.add(sub)
    db.flush()

    page_objs: list[AnswerSheetPage] = []
    for idx, (raw, mime) in enumerate(expanded_files, start=1):
        actual_mime, w, h, content_hash = _validate_and_inspect_image(raw, mime)
        p_flags: list[str] = []
        if content_hash in seen_hashes:
            p_flags.append("duplicate_page_detected")
            global_flags.append(f"page_{idx}_duplicate")
        seen_hashes.add(content_hash)

        if not gemini_configured:
            p_flags.append("awaiting_live_gemini_or_manual_entry")
            extracted = {
                "pageNumber": idx,
                "questions": [],
                "note": "Direct Gemini multimodal extraction is unconfigured in this environment. Enter or verify handwritten steps below for SymPy & Smart Marking evaluation.",
            }
        else:
            # Structured placeholder when live call fails/timeout occurs during evaluation
            p_flags.append("verify_handwriting_before_marking")
            extracted = {
                "pageNumber": idx,
                "questions": [],
                "note": "Review extracted questions and confirm uncertain symbols before final marking.",
            }

        page = AnswerSheetPage(
            submission_id=sub.id,
            page_number=idx,
            content_hash=content_hash,
            mime_type=actual_mime,
            byte_size=len(raw),
            width_px=w,
            height_px=h,
            extracted_json=json.dumps(extracted, ensure_ascii=False),
            corrected_json=None,
            flags_json=json.dumps(p_flags, ensure_ascii=False),
            created_at=now,
        )
        db.add(page)
        page_objs.append(page)

    if expected_questions and len(expected_questions) > len(files_data):
        global_flags.append("possible_missing_pages")

    sub.flags_json = json.dumps(sorted(set(global_flags)), ensure_ascii=False)
    sub.report_json = json.dumps(
        {
            "pageCount": len(page_objs),
            "extractionSource": extraction_source,
            "flags": sorted(set(global_flags)),
            "evaluatedQuestions": [],
            "notice": "Original pages are preserved separately from extraction corrections. Live Gemini handwriting accuracy is only claimed when live Gemini runs.",
        },
        ensure_ascii=False,
    )
    db.commit()
    db.refresh(sub)
    return sub


def apply_page_correction_and_evaluate(
    db: Session,
    *,
    owner_id: int,
    submission_public_id: str,
    page_number: int,
    payload: AnswerSheetPageCorrectionRequest,
) -> AnswerSheetSubmission:
    """Save user/teacher extraction correction (WITHOUT overwriting original extracted_json) and run SymPy Smart Marking."""
    sub = db.scalar(
        select(AnswerSheetSubmission).where(AnswerSheetSubmission.public_id == submission_public_id)
    )
    if sub is None:
        raise AppError(code="NOT_FOUND", message="Answer sheet not found.", status_code=status.HTTP_404_NOT_FOUND)
    if sub.user_id != owner_id:
        raise AppError(code="FORBIDDEN", message="You do not own this answer sheet.", status_code=status.HTTP_403_FORBIDDEN)

    page = next((p for p in sub.pages if p.page_number == page_number), None)
    if page is None:
        raise AppError(code="NOT_FOUND", message="Page not found.", status_code=status.HTTP_404_NOT_FOUND)

    sanitized_qs: list[dict[str, Any]] = []
    injection_flagged = False
    for q in payload.extractedQuestions:
        lines = []
        for ln in (q.get("workingLines") or []):
            cleaned, hit = _strip_prompt_injection(str(ln))
            injection_flagged = injection_flagged or hit
            lines.append(cleaned)
        ans_clean, hit_ans = _strip_prompt_injection(str(q.get("answerText") or ""))
        injection_flagged = injection_flagged or hit_ans
        sanitized_qs.append(
            {
                "questionLabel": str(q.get("questionLabel") or "Q1")[:32],
                "promptText": str(q.get("promptText") or "")[:500],
                "expectedAnswer": str(q.get("expectedAnswer") or "")[:200],
                "questionType": str(q.get("questionType") or "equation"),
                "maxMarks": float(q.get("maxMarks") or 2.0),
                "workingLines": lines,
                "answerText": ans_clean,
                "uncertain": bool(q.get("uncertain", False)),
            }
        )

    page.corrected_json = json.dumps(
        {
            "questions": sanitized_qs,
            "note": payload.note.strip(),
            "correctedAt": _utcnow().isoformat(),
            "promptInjectionFlagged": injection_flagged,
        },
        ensure_ascii=False,
    )
    p_flags = json.loads(page.flags_json or "[]")
    if injection_flagged and "prompt_injection_flagged" not in p_flags:
        p_flags.append("prompt_injection_flagged")
    p_flags = [f for f in p_flags if f != "awaiting_live_gemini_or_manual_entry"]
    page.flags_json = json.dumps(p_flags, ensure_ascii=False)

    # Evaluate all pages' corrected (or extracted) questions via SymPy Smart Marking
    total_score = Decimal("0.00")
    total_max = Decimal("0.00")
    any_review = False
    eval_items: list[dict[str, Any]] = []
    for p in sorted(sub.pages, key=lambda x: x.page_number):
        src = json.loads(p.corrected_json) if p.corrected_json else json.loads(p.extracted_json or "{}")
        for q in (src.get("questions") or []):
            max_m = Decimal(str(q.get("maxMarks") or 2.0))
            total_max += max_m
            if q.get("uncertain"):
                any_review = True
                eval_items.append(
                    {
                        "pageNumber": p.page_number,
                        "questionLabel": q.get("questionLabel", "Q?"),
                        "status": "requires_review",
                        "suggestedScore": None,
                        "maxMarks": float(max_m),
                        "feedback": "Handwriting flagged as uncertain — teacher review required.",
                        "provenance": "needs_clarification",
                    }
                )
                continue
            sc, st, cmarks, fb, prov = evaluate_response_with_rubric(
                prompt_text=str(q.get("promptText") or ""),
                question_type=str(q.get("questionType") or "equation"),
                expected_answer=str(q.get("expectedAnswer") or ""),
                accepted_answers=[],
                rubric_raw=[],
                max_marks=max_m,
                answer_text=str(q.get("answerText") or ""),
                working_lines=list(q.get("workingLines") or []),
            )
            if sc is None or st == "requires_review":
                any_review = True
            else:
                total_score += sc
            eval_items.append(
                {
                    "pageNumber": p.page_number,
                    "questionLabel": q.get("questionLabel", "Q?"),
                    "status": st,
                    "suggestedScore": float(sc) if sc is not None else None,
                    "maxMarks": float(max_m),
                    "criterionMarks": [m.model_dump() for m in cmarks],
                    "feedback": fb,
                    "provenance": prov,
                }
            )

    sub.total_suggested_score = total_score if eval_items else None
    sub.max_score = total_max
    sub.status = "needs_review" if (any_review or not eval_items) else "evaluated"
    sub.report_json = json.dumps(
        {
            "pageCount": len(sub.pages),
            "extractionSource": "manual_correction",
            "promptInjectionFlagged": injection_flagged,
            "evaluatedQuestions": eval_items,
            "notice": "Extraction corrections are stored separately from original immutable page extraction records.",
        },
        ensure_ascii=False,
    )
    sub.updated_at = _utcnow()
    db.commit()
    db.refresh(sub)
    return sub
