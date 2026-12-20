"""ArcNotes — private Smart Notebook with HTML/script XSS sanitization and answer-lock guard."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from uuid import uuid4

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.premium import (
    NotebookEntryCreateRequest,
    NotebookEntryResponse,
    NotebookEntryUpdateRequest,
)
from database.models import NotebookEntry

_SCRIPT_TAG_RE = re.compile(r"<\s*(script|iframe|object|embed|svg)[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL)
_EVENT_ATTR_RE = re.compile(r"on\w+\s*=", re.IGNORECASE)
_JS_URI_RE = re.compile(r"javascript\s*:", re.IGNORECASE)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sanitize_note_text(raw: str) -> str:
    cleaned = _SCRIPT_TAG_RE.sub("", raw or "")
    cleaned = _JS_URI_RE.sub("", cleaned)
    cleaned = _EVENT_ATTR_RE.sub("", cleaned)
    return cleaned.strip()


def _serialize(row: NotebookEntry) -> NotebookEntryResponse:
    return NotebookEntryResponse(
        id=row.public_id,
        notebookName=row.notebook_name,
        topicId=row.topic_id,
        title=row.title,
        contentText=row.content_text,
        formulaText=row.formula_text,
        sourceType=row.source_type,
        sourceRef=row.source_ref,
        provenance=row.provenance,
        isBookmarked=bool(row.is_bookmarked),
        isArchived=bool(row.is_archived),
        createdAt=row.created_at,
        updatedAt=row.updated_at,
    )


def create_note(db: Session, *, user_id: int, payload: NotebookEntryCreateRequest) -> NotebookEntryResponse:
    now = _utcnow()
    row = NotebookEntry(
        public_id=str(uuid4()),
        user_id=user_id,
        notebook_name=sanitize_note_text(payload.notebookName)[:80] or "General",
        topic_id=sanitize_note_text(payload.topicId)[:64] or "general",
        title=sanitize_note_text(payload.title)[:200] or "Untitled Note",
        content_text=sanitize_note_text(payload.contentText),
        formula_text=sanitize_note_text(payload.formulaText),
        source_type=payload.sourceType,
        source_ref=payload.sourceRef,
        provenance=payload.provenance,
        is_bookmarked=False,
        is_archived=False,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize(row)


def list_notes(
    db: Session,
    *,
    user_id: int,
    search: str | None = None,
    topic_id: str | None = None,
    include_archived: bool = False,
    bookmarked_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[NotebookEntryResponse]:
    stmt = select(NotebookEntry).where(NotebookEntry.user_id == user_id)
    if not include_archived:
        stmt = stmt.where(NotebookEntry.is_archived.is_(False))
    if bookmarked_only:
        stmt = stmt.where(NotebookEntry.is_bookmarked.is_(True))
    if topic_id:
        stmt = stmt.where(NotebookEntry.topic_id == topic_id)
    if search and search.strip():
        needle = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(NotebookEntry.title).like(needle)
            | func.lower(NotebookEntry.content_text).like(needle)
            | func.lower(NotebookEntry.formula_text).like(needle)
        )
    stmt = (
        stmt.order_by(NotebookEntry.is_bookmarked.desc(), NotebookEntry.updated_at.desc(), NotebookEntry.id.desc())
        .limit(min(limit, 100))
        .offset(max(offset, 0))
    )
    return [_serialize(r) for r in db.scalars(stmt).all()]


def update_note(
    db: Session,
    *,
    user_id: int,
    note_public_id: str,
    payload: NotebookEntryUpdateRequest,
) -> NotebookEntryResponse:
    row = db.scalar(select(NotebookEntry).where(NotebookEntry.public_id == note_public_id))
    if row is None:
        raise AppError(code="NOT_FOUND", message="Note not found.", status_code=status.HTTP_404_NOT_FOUND)
    if row.user_id != user_id:
        raise AppError(code="FORBIDDEN", message="You do not own this note.", status_code=status.HTTP_403_FORBIDDEN)
    if payload.notebookName is not None:
        row.notebook_name = sanitize_note_text(payload.notebookName)[:80] or row.notebook_name
    if payload.topicId is not None:
        row.topic_id = sanitize_note_text(payload.topicId)[:64] or row.topic_id
    if payload.title is not None:
        row.title = sanitize_note_text(payload.title)[:200] or row.title
    if payload.contentText is not None:
        row.content_text = sanitize_note_text(payload.contentText)
    if payload.formulaText is not None:
        row.formula_text = sanitize_note_text(payload.formulaText)
    if payload.isBookmarked is not None:
        row.is_bookmarked = payload.isBookmarked
    if payload.isArchived is not None:
        row.is_archived = payload.isArchived
    row.updated_at = _utcnow()
    db.commit()
    db.refresh(row)
    return _serialize(row)


def delete_note(db: Session, *, user_id: int, note_public_id: str) -> None:
    row = db.scalar(select(NotebookEntry).where(NotebookEntry.public_id == note_public_id))
    if row is None:
        raise AppError(code="NOT_FOUND", message="Note not found.", status_code=status.HTTP_404_NOT_FOUND)
    if row.user_id != user_id:
        raise AppError(code="FORBIDDEN", message="You do not own this note.", status_code=status.HTTP_403_FORBIDDEN)
    db.delete(row)
    db.commit()
