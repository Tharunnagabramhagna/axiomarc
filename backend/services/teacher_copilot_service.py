"""AI Teacher Copilot — editable drafts grounded in classroom aggregates (never auto-publishes)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
from uuid import uuid4

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.education import (
    CopilotDraftResponse,
    CopilotDraftUpdateRequest,
    CopilotGenerateRequest,
)
from backend.services.classroom_intelligence_service import build_classroom_intelligence
from database.models import Class, CopilotDraft


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _serialize(draft: CopilotDraft, class_pub: str | None = None) -> CopilotDraftResponse:
    return CopilotDraftResponse(
        id=draft.public_id,
        draftType=draft.draft_type,
        title=draft.title,
        topicId=draft.topic_id,
        gradeLevel=draft.grade_level,
        classId=class_pub,
        promptText=draft.prompt_text,
        content=json.loads(draft.content_json or "{}"),
        provenance=draft.provenance,
        status=draft.status,
        createdAt=draft.created_at,
        updatedAt=draft.updated_at,
    )


def _build_template_content(
    req: CopilotGenerateRequest,
    *,
    aggregate_priorities: list[str],
) -> tuple[str, dict[str, Any]]:
    topic_label = req.topicId.replace("_", " ").title()
    is_hi = req.language == "hi"
    if req.draftType == "lesson_plan":
        title = (
            f"{req.gradeLevel} · {topic_label} पाठ योजना ({req.durationMinutes} मिनट)"
            if is_hi
            else f"{req.gradeLevel} · {topic_label} Lesson Plan ({req.durationMinutes} min)"
        )
        content: dict[str, Any] = {
            "durationMinutes": req.durationMinutes,
            "learningObjectives": [
                f"Identify standard structure and key terms of {topic_label}.",
                "Execute balanced inverse algebraic steps without sign errors.",
                "Verify final solutions by substituting back into the original equation.",
            ],
            "sections": [
                {"phase": "Warm-up", "minutes": max(5, req.durationMinutes // 8), "activity": f"Quick diagnostic on prerequisite signs and terms."},
                {"phase": "Concept Explanation", "minutes": max(10, req.durationMinutes // 4), "activity": f"Worked example for {topic_label} highlighting common pitfalls."},
                {"phase": "Guided Practice", "minutes": max(10, req.durationMinutes // 3), "activity": "Pair-solve 2 progressive equations; inspect step-by-step equivalence."},
                {"phase": "Exit Check", "minutes": max(5, req.durationMinutes // 6), "activity": "Independent 1-question check using AxiomArc Smart Marking."},
            ],
            "practicePrompts": (
                ["x² - 5x + 6 = 0", "x² - 7x + 12 = 0", "x² - 4 = 0"]
                if req.topicId == "quadratic"
                else ["2x + 3 = 11", "3x - 5 = 10", "4x + 7 = 23"]
            ),
            "classroomAggregateNotes": aggregate_priorities,
            "approvalNotice": "Editable draft — review carefully before sharing or publishing.",
        }
        return title, content

    if req.draftType == "rubric":
        return f"{topic_label} · 5-Mark Step Rubric Draft", {
            "maxMarks": 5,
            "criteria": [
                {"id": "setup", "label": "Correct standard form / formula", "maxMarks": 1},
                {"id": "substitution", "label": "Correct substitution or factor setup", "maxMarks": 1},
                {"id": "transform", "label": "Valid algebraic transformation", "maxMarks": 1},
                {"id": "compute", "label": "Accurate arithmetic calculation", "maxMarks": 1},
                {"id": "final", "label": "Complete verified final answer", "maxMarks": 1},
            ],
            "approvalNotice": "Draft rubric — save into Question Vault only after teacher review.",
        }

    return f"{req.draftType.replace('_', ' ').title()} · {topic_label}", {
        "summary": f"Structured {req.draftType.replace('_', ' ')} draft for {req.gradeLevel} {topic_label}.",
        "promptUsed": req.prompt,
        "keyPoints": [
            f"Align exercises with {topic_label} prerequisites.",
            "Include explicit sign-check checkpoints.",
            "Accept valid alternative methods (e.g., factoring, completing the square, quadratic formula).",
        ],
        "classroomAggregateNotes": aggregate_priorities,
        "approvalNotice": "Teacher approval required before publishing to students.",
    }


def generate_copilot_draft(
    db: Session,
    *,
    teacher_id: int,
    payload: CopilotGenerateRequest,
) -> CopilotDraftResponse:
    class_pk: int | None = None
    class_pub: str | None = None
    priorities: list[str] = []
    if payload.classId:
        cls = db.scalar(select(Class).where(Class.public_id == payload.classId))
        if cls is None or cls.teacher_id != teacher_id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not own the requested classroom.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        class_pk = cls.id
        class_pub = cls.public_id
        # Aggregate-only, privacy-suppressed insights — NEVER private practice or student names!
        intel = build_classroom_intelligence(db, teacher_id=teacher_id, class_public_id=cls.public_id)
        priorities = intel.teachingPriorities

    title, content = _build_template_content(payload, aggregate_priorities=priorities)
    now = _utcnow()
    draft = CopilotDraft(
        public_id=str(uuid4()),
        teacher_id=teacher_id,
        class_id=class_pk,
        draft_type=payload.draftType,
        title=title,
        topic_id=payload.topicId,
        grade_level=payload.gradeLevel,
        prompt_text=payload.prompt.strip(),
        content_json=json.dumps(content, ensure_ascii=False),
        provenance="deterministic_template",
        status="draft",  # NEVER auto-published
        created_at=now,
        updated_at=now,
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return _serialize(draft, class_pub=class_pub)


def list_copilot_drafts(db: Session, *, teacher_id: int) -> list[CopilotDraftResponse]:
    rows = list(
        db.scalars(
            select(CopilotDraft)
            .where(CopilotDraft.teacher_id == teacher_id)
            .order_by(CopilotDraft.updated_at.desc())
            .limit(50)
        ).all()
    )
    return [_serialize(r) for r in rows]


def update_copilot_draft(
    db: Session,
    *,
    teacher_id: int,
    draft_public_id: str,
    payload: CopilotDraftUpdateRequest,
) -> CopilotDraftResponse:
    draft = db.scalar(select(CopilotDraft).where(CopilotDraft.public_id == draft_public_id))
    if draft is None:
        raise AppError(code="NOT_FOUND", message="Copilot draft not found.", status_code=status.HTTP_404_NOT_FOUND)
    if draft.teacher_id != teacher_id:
        raise AppError(code="FORBIDDEN", message="You do not own this draft.", status_code=status.HTTP_403_FORBIDDEN)
    if payload.title is not None:
        draft.title = payload.title.strip()
    if payload.content is not None:
        draft.content_json = json.dumps(payload.content, ensure_ascii=False)
    if payload.status is not None:
        draft.status = payload.status
    draft.updated_at = _utcnow()
    db.commit()
    db.refresh(draft)
    return _serialize(draft)
