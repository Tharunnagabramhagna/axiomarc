"""Adaptive Assignments — pool-backed, fair, idempotent variant allocation up to 1,000+ students."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
from typing import Any
from uuid import uuid4

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.education import (
    AdaptiveAssignmentCreateRequest,
    AdaptiveAssignmentResponse,
    StudentAdaptiveVariantResponse,
    _decimal_to_float,
)
from database.models import (
    AdaptiveAssignment,
    AdaptiveVariantAllocation,
    Class,
    ConceptMastery,
    Membership,
    QuestionItem,
    User,
)

_ZERO = Decimal("0.00")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _q2(val: Decimal | float | int) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _serialize_adaptive(
    db: Session,
    aa: AdaptiveAssignment,
    class_public_id: str,
) -> AdaptiveAssignmentResponse:
    pool = json.loads(aa.question_pool_json or "[]")
    allocs = list(
        db.scalars(
            select(AdaptiveVariantAllocation.variant_tier).where(
                AdaptiveVariantAllocation.adaptive_assignment_id == aa.id
            )
        ).all()
    )
    breakdown = dict(Counter(allocs))
    return AdaptiveAssignmentResponse(
        id=aa.public_id,
        classId=class_public_id,
        title=aa.title,
        topicId=aa.topic_id,
        learningObjective=aa.learning_objective,
        difficultyRange=aa.difficulty_range,
        totalMarks=_decimal_to_float(aa.total_marks) or 0.0,
        status=aa.status,
        poolCount=len(pool),
        allocatedStudentCount=len(allocs),
        tierBreakdown=breakdown,
        createdAt=aa.created_at,
        publishedAt=aa.published_at,
    )


def create_adaptive_assignment(
    db: Session,
    *,
    teacher_id: int,
    payload: AdaptiveAssignmentCreateRequest,
) -> AdaptiveAssignmentResponse:
    cls = db.scalar(select(Class).where(Class.public_id == payload.classId))
    if cls is None or cls.teacher_id != teacher_id:
        raise AppError(code="FORBIDDEN", message="You do not own this classroom.", status_code=status.HTTP_403_FORBIDDEN)

    q_rows = list(
        db.scalars(
            select(QuestionItem).where(QuestionItem.public_id.in_(payload.questionIds))
        ).all()
    )
    if not q_rows:
        raise AppError(code="EMPTY_POOL", message="Select at least one approved Question Vault item.", status_code=status.HTTP_400_BAD_REQUEST)

    pool_snapshots: list[dict[str, Any]] = []
    for q in q_rows:
        if q.owner_id != teacher_id:
            raise AppError(code="FORBIDDEN", message="Cannot use another teacher's private question.", status_code=status.HTTP_403_FORBIDDEN)
        if q.status != "approved":
            raise AppError(code="QUESTION_NOT_APPROVED", message="All pool questions must be approved first.", status_code=status.HTTP_400_BAD_REQUEST)
        pool_snapshots.append(
            {
                "questionId": q.public_id,
                "version": q.version,
                "difficulty": q.difficulty,
                "topicId": q.topic_id,
                "conceptId": q.concept_id,
                "promptText": q.prompt_text,
                "questionType": q.question_type,
                "options": json.loads(q.options_json or "[]"),
                "expectedAnswer": q.expected_answer,
                "rubric": json.loads(q.rubric_json or "[]"),
                "maxMarks": float(_q2(q.max_marks)),
            }
        )

    total_marks = _q2(pool_snapshots[0]["maxMarks"]) if pool_snapshots else _ZERO
    now = _utcnow()
    aa = AdaptiveAssignment(
        public_id=str(uuid4()),
        teacher_id=teacher_id,
        class_id=cls.id,
        title=payload.title.strip(),
        topic_id=payload.topicId,
        learning_objective=payload.learningObjective.strip() or f"Demonstrate mastery in {payload.topicId}.",
        difficulty_range=payload.difficultyRange,
        total_marks=total_marks,
        question_pool_json=json.dumps(pool_snapshots, ensure_ascii=False),
        status="draft",
        created_at=now,
    )
    db.add(aa)
    db.commit()
    db.refresh(aa)
    return _serialize_adaptive(db, aa, cls.public_id)


def _select_variant_for_student(
    pool: list[dict[str, Any]],
    *,
    personalization_enabled: bool,
    mastery_score: float | None,
    recurring_mistakes: int,
    evidence_count: int,
) -> tuple[str, list[dict[str, Any]], str]:
    """Deterministic, fair variant selection — neutral baseline when evidence is missing or disabled."""
    by_diff: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in pool:
        by_diff[str(item.get("difficulty", "standard"))].append(item)

    if not personalization_enabled or evidence_count < 2:
        chosen = by_diff.get("standard") or pool[:1]
        return "baseline", [chosen[0]], "Neutral baseline variant — personalization disabled or insufficient verified evidence."

    if recurring_mistakes > 0 or (mastery_score is not None and mastery_score < 0.6):
        chosen = by_diff.get("foundational") or by_diff.get("standard") or pool[:1]
        return "reinforcement", [chosen[0]], "Targeted reinforcement variant matched to recent verified practice needs (same learning objective)."

    if mastery_score is not None and mastery_score >= 0.85 and recurring_mistakes == 0:
        chosen = by_diff.get("challenge") or by_diff.get("standard") or pool[:1]
        return "stretch", [chosen[0]], "Stretch variant matched to strong verified evidence."

    chosen = by_diff.get("standard") or pool[:1]
    return "standard", [chosen[0]], "Standard variant matched to developing mastery."


def publish_and_allocate_adaptive_assignment(
    db: Session,
    *,
    teacher_id: int,
    assignment_public_id: str,
    publish_request_id: str,
) -> AdaptiveAssignmentResponse:
    """Atomically publish and bulk-allocate variants across ALL enrolled students (100–1,000+ fast!)."""
    aa = db.scalar(select(AdaptiveAssignment).where(AdaptiveAssignment.public_id == assignment_public_id))
    if aa is None:
        raise AppError(code="NOT_FOUND", message="Adaptive assignment not found.", status_code=status.HTTP_404_NOT_FOUND)
    if aa.teacher_id != teacher_id:
        raise AppError(code="FORBIDDEN", message="Only the owning teacher can publish this assignment.", status_code=status.HTTP_403_FORBIDDEN)
    cls = db.get(Class, aa.class_id)
    assert cls is not None

    if aa.status == "published":
        if aa.publish_request_id == publish_request_id:
            return _serialize_adaptive(db, aa, cls.public_id)
        raise AppError(code="ALREADY_PUBLISHED", message="This adaptive assignment is already published.", status_code=status.HTTP_409_CONFLICT)

    pool = json.loads(aa.question_pool_json or "[]")
    if not pool:
        raise AppError(code="EMPTY_POOL", message="Question pool is empty.", status_code=status.HTTP_400_BAD_REQUEST)

    # Single bulk query for enrolled students + personalization flag + topic mastery (ZERO N+1!)
    members = list(
        db.execute(
            select(Membership.student_id, User.personalization_enabled)
            .join(User, User.id == Membership.student_id)
            .where(Membership.class_id == cls.id)
        ).all()
    )
    student_ids = [int(m.student_id) for m in members]
    mastery_map: dict[int, tuple[float | None, int, int]] = {}
    if student_ids:
        for i in range(0, len(student_ids), 500):
            chunk = student_ids[i : i + 500]
            mrows = list(
                db.execute(
                    select(
                        ConceptMastery.user_id,
                        ConceptMastery.mastery_score,
                        ConceptMastery.recurring_mistakes,
                        ConceptMastery.evidence_count,
                    ).where(ConceptMastery.user_id.in_(chunk))
                ).all()
            )
            for uid, sc, rec, ev_c in mrows:
                prev = mastery_map.get(int(uid))
                if prev is None or int(ev_c) > prev[2]:
                    mastery_map[int(uid)] = (sc, int(rec), int(ev_c))

    now = _utcnow()
    # Keep already-started allocations untouched; bulk-insert missing allocations cleanly
    existing_allocated = set(
        db.scalars(
            select(AdaptiveVariantAllocation.student_id).where(
                AdaptiveVariantAllocation.adaptive_assignment_id == aa.id
            )
        ).all()
    )
    to_insert: list[AdaptiveVariantAllocation] = []
    for stu_id, pers_ok in members:
        uid = int(stu_id)
        if uid in existing_allocated:
            continue
        sc, rec, ev_c = mastery_map.get(uid, (None, 0, 0))
        tier, snaps, reason = _select_variant_for_student(
            pool,
            personalization_enabled=bool(pers_ok),
            mastery_score=sc,
            recurring_mistakes=rec,
            evidence_count=ev_c,
        )
        to_insert.append(
            AdaptiveVariantAllocation(
                adaptive_assignment_id=aa.id,
                student_id=uid,
                variant_tier=tier,
                question_snapshots_json=json.dumps(snaps, ensure_ascii=False),
                allocation_reason=reason,
                status="assigned",
                assigned_at=now,
            )
        )

    if to_insert:
        db.bulk_save_objects(to_insert)

    aa.status = "published"
    aa.publish_request_id = publish_request_id
    aa.published_at = now
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        refreshed = db.scalar(select(AdaptiveAssignment).where(AdaptiveAssignment.public_id == assignment_public_id))
        assert refreshed is not None
        return _serialize_adaptive(db, refreshed, cls.public_id)

    db.refresh(aa)
    # Batch idempotent in-app notifications for enrolled students (never N+1!)
    if student_ids:
        try:
            from backend.services.notification_service import create_batch_notifications_for_users

            create_batch_notifications_for_users(
                db,
                event_prefix=f"adaptive-pub:{aa.public_id}",
                user_ids=student_ids,
                category="assignments",
                title=f"New adaptive assignment: {aa.title}",
                body="A personalized assignment variant is ready in your Education hub.",
                link_path="/education",
            )
        except Exception:
            pass
    return _serialize_adaptive(db, aa, cls.public_id)


def list_student_adaptive_variants(
    db: Session,
    *,
    student_id: int,
) -> list[StudentAdaptiveVariantResponse]:
    """Return ONLY the authenticated student's own assigned variants (NO answer keys or rubrics!)."""
    rows = list(
        db.execute(
            select(AdaptiveVariantAllocation, AdaptiveAssignment)
            .join(AdaptiveAssignment, AdaptiveAssignment.id == AdaptiveVariantAllocation.adaptive_assignment_id)
            .where(
                AdaptiveVariantAllocation.student_id == student_id,
                AdaptiveAssignment.status == "published",
            )
            .order_by(AdaptiveVariantAllocation.assigned_at.desc())
            .limit(50)
        ).all()
    )
    out: list[StudentAdaptiveVariantResponse] = []
    for alloc, aa in rows:
        raw_snaps = json.loads(alloc.question_snapshots_json or "[]")
        # Strip protected answer keys and rubrics from student variant payloads!
        safe_questions = [
            {
                "questionId": q.get("questionId"),
                "version": q.get("version"),
                "difficulty": q.get("difficulty"),
                "topicId": q.get("topicId"),
                "promptText": q.get("promptText"),
                "questionType": q.get("questionType"),
                "options": q.get("options", []),
                "maxMarks": q.get("maxMarks"),
            }
            for q in raw_snaps
        ]
        out.append(
            StudentAdaptiveVariantResponse(
                assignmentId=aa.public_id,
                title=aa.title,
                topicId=aa.topic_id,
                learningObjective=aa.learning_objective,
                variantTier=alloc.variant_tier,
                allocationReason=alloc.allocation_reason,
                status=alloc.status,
                totalMarks=_decimal_to_float(aa.total_marks) or 0.0,
                questions=safe_questions,
                assignedAt=alloc.assigned_at,
            )
        )
    return out
