"""ArcShare — secure PDF export (reportlab) and revocable CSPRNG share links with answer-lock guards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import secrets
from uuid import uuid4

from fastapi import status
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.premium import PdfExportRequest, ShareCreateRequest, ShareResponse
from backend.services.exam_studio_service import get_active_exam_locked_problems
from database.models import SharedExport


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _check_export_allowed(db: Session, *, user_id: int, title: str, text_blob: str) -> None:
    """Block exporting active protected examination prompts while an exam session is in progress."""
    locked_prompts = get_active_exam_locked_problems(db, user_id=user_id)
    if not locked_prompts:
        return
    combined = f"{title} {text_blob}".lower()
    for lp in locked_prompts:
        snippet = lp.strip().lower()[:24]
        if snippet and snippet in combined:
            raise AppError(
                code="EXPORT_BLOCKED_ACTIVE_EXAM",
                message="Exports referencing an active timed examination problem are blocked until the exam ends.",
                status_code=status.HTTP_403_FORBIDDEN,
            )


def render_export_pdf(db: Session, *, user_id: int, payload: PdfExportRequest) -> bytes:
    """Render clean PDF bytes with ReportLab while enforcing active-exam export lock."""
    _check_export_allowed(db, user_id=user_id, title=payload.title, text_blob="\n".join(payload.bodyLines))

    buf = BytesIO()
    pdf = canvas.Canvas(buf, pagesize=letter)
    w, h = letter
    y = h - 56

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(50, y, payload.title[:90])
    y -= 20
    pdf.setFont("Helvetica", 9)
    pdf.drawString(50, y, f"AxiomArc Export · Provenance: {payload.provenanceLabel}")
    y -= 26

    if payload.formula.strip():
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(50, y, f"Formula: {payload.formula.strip()[:100]}")
        y -= 22

    pdf.setFont("Helvetica", 11)
    for line in payload.bodyLines:
        safe = str(line).encode("latin-1", "replace").decode("latin-1")
        while len(safe) > 88:
            pdf.drawString(50, y, safe[:88])
            safe = safe[88:]
            y -= 15
            if y < 56:
                pdf.showPage()
                pdf.setFont("Helvetica", 11)
                y = h - 56
        pdf.drawString(50, y, safe)
        y -= 16
        if y < 56:
            pdf.showPage()
            pdf.setFont("Helvetica", 11)
            y = h - 56

    pdf.save()
    return buf.getvalue()


def create_share_link(db: Session, *, owner_id: int, payload: ShareCreateRequest) -> ShareResponse:
    _check_export_allowed(db, user_id=owner_id, title=payload.title, text_blob=json.dumps(payload.content))
    now = _utcnow()
    token = secrets.token_urlsafe(32)
    row = SharedExport(
        public_id=str(uuid4()),
        token=token,
        owner_id=owner_id,
        export_type=payload.exportType,
        title=payload.title.strip()[:200],
        content_json=json.dumps(payload.content, ensure_ascii=False),
        provenance=payload.provenance,
        expires_at=now + timedelta(hours=payload.expiresHours),
        revoked_at=None,
        created_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ShareResponse(
        id=row.public_id,
        token=row.token,
        exportType=row.export_type,
        title=row.title,
        provenance=row.provenance,
        expiresAt=row.expires_at,
        revokedAt=row.revoked_at,
        createdAt=row.created_at,
    )


def revoke_share_link(db: Session, *, owner_id: int, share_public_id: str) -> ShareResponse:
    row = db.scalar(select(SharedExport).where(SharedExport.public_id == share_public_id))
    if row is None:
        raise AppError(code="NOT_FOUND", message="Share record not found.", status_code=status.HTTP_404_NOT_FOUND)
    if row.owner_id != owner_id:
        raise AppError(code="FORBIDDEN", message="You do not own this share record.", status_code=status.HTTP_403_FORBIDDEN)
    row.revoked_at = _utcnow()
    db.commit()
    db.refresh(row)
    return ShareResponse(
        id=row.public_id,
        token=row.token,
        exportType=row.export_type,
        title=row.title,
        provenance=row.provenance,
        expiresAt=row.expires_at,
        revokedAt=row.revoked_at,
        createdAt=row.created_at,
    )


def fetch_shared_by_token(db: Session, *, token: str) -> dict[str, object]:
    """Public CSPRNG-protected read without exposing owner account identifiers."""
    row = db.scalar(select(SharedExport).where(SharedExport.token == token))
    if row is None:
        raise AppError(code="NOT_FOUND", message="Shared item not found.", status_code=status.HTTP_404_NOT_FOUND)
    if row.revoked_at is not None:
        raise AppError(code="SHARE_REVOKED", message="This shared link has been revoked.", status_code=status.HTTP_410_GONE)
    exp = _as_utc(row.expires_at)
    if exp is not None and exp <= _utcnow():
        raise AppError(code="SHARE_EXPIRED", message="This shared link has expired.", status_code=status.HTTP_410_GONE)
    return {
        "title": row.title,
        "exportType": row.export_type,
        "provenance": row.provenance,
        "content": json.loads(row.content_json or "{}"),
        "expiresAt": exp.isoformat() if exp else None,
    }
