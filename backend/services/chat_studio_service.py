"""Chat Studio — owner-isolated conversation management (rename, pin, folder, search, archive, delete)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.premium import ConversationListItem, ConversationUpdateRequest
from database.models import Conversation, ConversationMessage


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def list_user_conversations(
    db: Session,
    *,
    owner_id: int,
    search: str | None = None,
    folder: str | None = None,
    include_archived: bool = False,
    limit: int = 40,
    offset: int = 0,
) -> list[ConversationListItem]:
    stmt = select(Conversation).where(Conversation.owner_id == owner_id)
    if not include_archived:
        stmt = stmt.where(Conversation.is_archived.is_(False))
    if folder is not None and folder.strip():
        stmt = stmt.where(Conversation.folder == folder.strip())
    if search and search.strip():
        needle = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Conversation.title).like(needle)
            | func.lower(Conversation.problem_text).like(needle)
        )
    stmt = (
        stmt.order_by(Conversation.is_pinned.desc(), Conversation.updated_at.desc(), Conversation.id.desc())
        .limit(min(limit, 100))
        .offset(max(offset, 0))
    )
    convs = list(db.scalars(stmt).all())
    if not convs:
        return []
    conv_ids = [c.id for c in convs]
    cnt_rows = list(
        db.execute(
            select(ConversationMessage.conversation_id, func.count(ConversationMessage.id))
            .where(ConversationMessage.conversation_id.in_(conv_ids))
            .group_by(ConversationMessage.conversation_id)
        ).all()
    )
    cnt_map = {int(cid): int(cnt) for cid, cnt in cnt_rows}
    return [
        ConversationListItem(
            id=c.public_id,
            title=c.title,
            folder=c.folder or "",
            topic=c.topic,
            language=c.language,
            isPinned=bool(c.is_pinned),
            isArchived=bool(c.is_archived),
            messageCount=cnt_map.get(c.id, 0),
            createdAt=c.created_at,
            updatedAt=c.updated_at,
        )
        for c in convs
    ]


def update_user_conversation(
    db: Session,
    *,
    owner_id: int,
    conversation_public_id: str,
    payload: ConversationUpdateRequest,
) -> ConversationListItem:
    conv = db.scalar(select(Conversation).where(Conversation.public_id == conversation_public_id))
    if conv is None:
        raise AppError(code="NOT_FOUND", message="Conversation not found.", status_code=status.HTTP_404_NOT_FOUND)
    if conv.owner_id != owner_id:
        raise AppError(code="FORBIDDEN", message="You do not own this conversation.", status_code=status.HTTP_403_FORBIDDEN)
    if payload.title is not None:
        conv.title = payload.title.strip()[:200]
    if payload.folder is not None:
        conv.folder = payload.folder.strip()[:64]
    if payload.isPinned is not None:
        conv.is_pinned = payload.isPinned
    if payload.isArchived is not None:
        conv.is_archived = payload.isArchived
        conv.archived_at = _utcnow() if payload.isArchived else None
    conv.updated_at = _utcnow()
    db.commit()
    db.refresh(conv)
    cnt = int(
        db.scalar(select(func.count(ConversationMessage.id)).where(ConversationMessage.conversation_id == conv.id)) or 0
    )
    return ConversationListItem(
        id=conv.public_id,
        title=conv.title,
        folder=conv.folder or "",
        topic=conv.topic,
        language=conv.language,
        isPinned=bool(conv.is_pinned),
        isArchived=bool(conv.is_archived),
        messageCount=cnt,
        createdAt=conv.created_at,
        updatedAt=conv.updated_at,
    )


def delete_user_conversation(db: Session, *, owner_id: int, conversation_public_id: str) -> None:
    """Delete conversation ONLY — never deletes historical mathematical attempts or Learning DNA."""
    conv = db.scalar(select(Conversation).where(Conversation.public_id == conversation_public_id))
    if conv is None:
        raise AppError(code="NOT_FOUND", message="Conversation not found.", status_code=status.HTTP_404_NOT_FOUND)
    if conv.owner_id != owner_id:
        raise AppError(code="FORBIDDEN", message="You do not own this conversation.", status_code=status.HTTP_403_FORBIDDEN)
    db.delete(conv)
    db.commit()
