"""Focus Studio — timestamp-based study sessions strictly separate from authoritative ExamSession timers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.premium import FocusSessionResponse, FocusStartRequest
from database.models import FocusSession


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _serialize(row: FocusSession) -> FocusSessionResponse:
    now = _utcnow()
    ends = _as_utc(row.ends_at)
    rem = max(0, int((ends - now).total_seconds())) if row.status == "running" else 0
    return FocusSessionResponse(
        id=row.public_id,
        label=row.label,
        durationMinutes=row.duration_minutes,
        breakMinutes=row.break_minutes,
        status=row.status,
        startedAt=_as_utc(row.started_at),
        endsAt=ends,
        remainingSeconds=rem,
        completedAt=row.completed_at,
    )


def start_focus_session(db: Session, *, user_id: int, payload: FocusStartRequest) -> FocusSessionResponse:
    now = _utcnow()
    row = FocusSession(
        public_id=str(uuid4()),
        user_id=user_id,
        label=payload.label.strip()[:160],
        duration_minutes=payload.durationMinutes,
        break_minutes=payload.breakMinutes,
        status="running",
        started_at=now,
        ends_at=now + timedelta(minutes=payload.durationMinutes),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize(row)


def get_active_or_latest_focus(db: Session, *, user_id: int) -> FocusSessionResponse | None:
    row = db.scalar(
        select(FocusSession)
        .where(FocusSession.user_id == user_id)
        .order_by(FocusSession.started_at.desc(), FocusSession.id.desc())
        .limit(1)
    )
    if row is None:
        return None
    if row.status == "running" and _as_utc(row.ends_at) <= _utcnow():
        row.status = "completed"
        row.completed_at = _utcnow()
        db.commit()
        db.refresh(row)
    return _serialize(row)


def update_focus_status(
    db: Session,
    *,
    user_id: int,
    session_public_id: str,
    target_status: str,
) -> FocusSessionResponse:
    row = db.scalar(select(FocusSession).where(FocusSession.public_id == session_public_id))
    if row is None:
        raise AppError(code="NOT_FOUND", message="Focus session not found.", status_code=status.HTTP_404_NOT_FOUND)
    if row.user_id != user_id:
        raise AppError(code="FORBIDDEN", message="You do not own this focus session.", status_code=status.HTTP_403_FORBIDDEN)
    if target_status not in ("running", "paused", "completed", "stopped"):
        raise AppError(code="INVALID_STATUS", message="Unsupported focus status.", status_code=status.HTTP_400_BAD_REQUEST)
    row.status = target_status
    if target_status == "completed":
        row.completed_at = _utcnow()
    db.commit()
    db.refresh(row)
    return _serialize(row)
