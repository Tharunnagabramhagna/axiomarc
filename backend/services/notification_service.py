"""ArcConnect — idempotent, preference-aware in-app notification center with batch classroom delivery."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.premium import (
    NotificationListResponse,
    NotificationPreferencesSchema,
    NotificationResponse,
)
from database.models import NotificationItem, NotificationPreference


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_preferences(db: Session, *, user_id: int) -> NotificationPreferencesSchema:
    row = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
    if row is None:
        return NotificationPreferencesSchema()
    return NotificationPreferencesSchema(
        assignmentsEnabled=bool(row.assignments_enabled),
        examsEnabled=bool(row.exams_enabled),
        studyRemindersEnabled=bool(row.study_reminders_enabled),
        milestonesEnabled=bool(row.milestones_enabled),
        securityEnabled=bool(row.security_enabled),
    )


def update_preferences(
    db: Session,
    *,
    user_id: int,
    payload: NotificationPreferencesSchema,
) -> NotificationPreferencesSchema:
    row = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
    if row is None:
        row = NotificationPreference(user_id=user_id, updated_at=_utcnow())
        db.add(row)
    row.assignments_enabled = payload.assignmentsEnabled
    row.exams_enabled = payload.examsEnabled
    row.study_reminders_enabled = payload.studyRemindersEnabled
    row.milestones_enabled = payload.milestonesEnabled
    row.security_enabled = payload.securityEnabled
    row.updated_at = _utcnow()
    db.commit()
    return payload


def create_notification_idempotent(
    db: Session,
    *,
    event_key: str,
    user_id: int,
    category: str,
    title: str,
    body: str,
    link_path: str = "/",
) -> bool:
    """Insert one notification safely (no duplicates on retries/concurrency)."""
    existing = db.scalar(select(NotificationItem.id).where(NotificationItem.event_key == event_key))
    if existing is not None:
        return False
    row = NotificationItem(
        public_id=str(uuid4()),
        event_key=event_key[:160],
        user_id=user_id,
        category=category[:32],
        title=title[:180],
        body=body[:500],
        link_path=link_path[:180],
        is_read=False,
        created_at=_utcnow(),
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
        db.commit()
        return True
    except IntegrityError:
        return False


def create_batch_notifications_for_users(
    db: Session,
    *,
    event_prefix: str,
    user_ids: list[int],
    category: str,
    title: str,
    body: str,
    link_path: str = "/education",
) -> int:
    """Fast batch insert for up to 1,000+ classroom students without N+1 calls or duplicates."""
    if not user_ids:
        return 0
    unique_ids = list(dict.fromkeys(user_ids))
    keys = [f"{event_prefix}:u{uid}"[:160] for uid in unique_ids]
    existing_keys: set[str] = set()
    for i in range(0, len(keys), 500):
        chunk = keys[i : i + 500]
        existing_keys.update(
            db.scalars(select(NotificationItem.event_key).where(NotificationItem.event_key.in_(chunk))).all()
        )
    now = _utcnow()
    to_add: list[NotificationItem] = []
    for uid, key in zip(unique_ids, keys):
        if key in existing_keys:
            continue
        to_add.append(
            NotificationItem(
                public_id=str(uuid4()),
                event_key=key,
                user_id=uid,
                category=category[:32],
                title=title[:180],
                body=body[:500],
                link_path=link_path[:180],
                is_read=False,
                created_at=now,
            )
        )
    if to_add:
        db.bulk_save_objects(to_add)
        db.commit()
    return len(to_add)


def list_notifications(
    db: Session,
    *,
    user_id: int,
    unread_only: bool = False,
    limit: int = 40,
    offset: int = 0,
) -> NotificationListResponse:
    unread_cnt = int(
        db.scalar(
            select(func.count(NotificationItem.id)).where(
                NotificationItem.user_id == user_id,
                NotificationItem.is_read.is_(False),
            )
        )
        or 0
    )
    stmt = select(NotificationItem).where(NotificationItem.user_id == user_id)
    if unread_only:
        stmt = stmt.where(NotificationItem.is_read.is_(False))
    stmt = stmt.order_by(NotificationItem.created_at.desc(), NotificationItem.id.desc()).limit(min(limit, 100)).offset(max(offset, 0))
    rows = list(db.scalars(stmt).all())
    return NotificationListResponse(
        unreadCount=unread_cnt,
        items=[
            NotificationResponse(
                id=r.public_id,
                category=r.category,
                title=r.title,
                body=r.body,
                linkPath=r.link_path,
                isRead=bool(r.is_read),
                readAt=r.read_at,
                createdAt=r.created_at,
            )
            for r in rows
        ],
    )


def mark_notification_read(db: Session, *, user_id: int, notification_public_id: str) -> None:
    row = db.scalar(select(NotificationItem).where(NotificationItem.public_id == notification_public_id))
    if row is None:
        raise AppError(code="NOT_FOUND", message="Notification not found.", status_code=status.HTTP_404_NOT_FOUND)
    if row.user_id != user_id:
        raise AppError(code="FORBIDDEN", message="You do not own this notification.", status_code=status.HTTP_403_FORBIDDEN)
    if not row.is_read:
        row.is_read = True
        row.read_at = _utcnow()
        db.commit()


def mark_all_notifications_read(db: Session, *, user_id: int) -> int:
    res = db.execute(
        update(NotificationItem)
        .where(NotificationItem.user_id == user_id, NotificationItem.is_read.is_(False))
        .values(is_read=True, read_at=_utcnow())
    )
    db.commit()
    return int(res.rowcount or 0)
