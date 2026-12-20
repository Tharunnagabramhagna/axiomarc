"""Study Navigator — deterministic exam study planner grounded in Learning DNA."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from uuid import uuid4

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.education import (
    StudyPlanCreateRequest,
    StudyPlanResponse,
    StudyTaskResponse,
    StudyTaskUpdateRequest,
)
from backend.services.knowledge_taxonomy import CONCEPT_MAP
from database.models import ConceptMastery, StudyPlan, StudyTask, User


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _serialize_plan(plan: StudyPlan) -> StudyPlanResponse:
    tasks = sorted(plan.tasks, key=lambda t: (t.scheduled_date, t.order_index, t.id))
    completed = sum(1 for t in tasks if t.status == "completed")
    total_mins = sum(t.duration_minutes for t in tasks)
    return StudyPlanResponse(
        id=plan.public_id,
        title=plan.title,
        subject=plan.subject,
        examDate=plan.exam_date,
        dailyMinutes=plan.daily_minutes,
        sessionMinutes=plan.session_minutes,
        preferredDays=json.loads(plan.preferred_days_json or "[0,1,2,3,4,5,6]"),
        difficultyPref=plan.difficulty_pref,
        topics=json.loads(plan.topics_json or "[]"),
        goalsText=plan.goals_text,
        status=plan.status,
        usesPersonalization=bool(plan.uses_personalization),
        summaryNote=plan.summary_note,
        completedTasks=completed,
        totalTasks=len(tasks),
        totalMinutesScheduled=total_mins,
        tasks=[
            StudyTaskResponse(
                id=t.id,
                scheduledDate=t.scheduled_date,
                topicId=t.topic_id,
                conceptId=t.concept_id,
                title=t.title,
                taskType=t.task_type,
                durationMinutes=t.duration_minutes,
                practicePrompt=t.practice_prompt,
                status=t.status,
                reason=t.reason,
                orderIndex=t.order_index,
                completedAt=t.completed_at,
            )
            for t in tasks
        ],
        createdAt=plan.created_at,
        updatedAt=plan.updated_at,
    )


def _pick_concepts_for_plan(
    db: Session,
    *,
    user: User,
    requested_topics: list[str],
) -> tuple[list[tuple[str, str, str, str, str]], bool]:
    """Return ordered (concept_id, topic_id, title, prompt, reason) + whether personalized."""
    all_nodes = list(CONCEPT_MAP.values())
    if requested_topics:
        filtered = [n for n in all_nodes if n.topic_id in requested_topics]
        if filtered:
            all_nodes = filtered

    personalization = bool(getattr(user, "personalization_enabled", True))
    mastery_by_cid: dict[str, ConceptMastery] = {}
    if personalization:
        rows = list(db.scalars(select(ConceptMastery).where(ConceptMastery.user_id == user.id)).all())
        mastery_by_cid = {r.concept_id: r for r in rows}

    has_evidence = personalization and any(r.evidence_count >= 2 for r in mastery_by_cid.values())

    def _priority(node):
        if not has_evidence:
            return (0, node.id)
        m = mastery_by_cid.get(node.id)
        if m is None or m.evidence_count < 2:
            return (1, node.id)
        if m.recurring_mistakes > 0:
            return (0, node.id)
        sc = m.mastery_score if m.mastery_score is not None else 0.5
        return (2 if sc >= 0.8 else 0, node.id)

    ordered = sorted(all_nodes, key=_priority)
    result: list[tuple[str, str, str, str, str]] = []
    for n in ordered:
        m = mastery_by_cid.get(n.id) if has_evidence else None
        if not has_evidence:
            reason = "Neutral baseline diagnostic — insufficient verified Learning DNA evidence yet."
        elif m is None or m.evidence_count < 2:
            reason = "Not yet assessed — scheduled to verify baseline fluency."
        elif m.recurring_mistakes > 0:
            reason = f"Priority review — {m.recurring_mistakes} recurring mistake pattern(s) detected."
        elif (m.mastery_score or 0) < 0.8:
            reason = "Developing concept — targeted practice recommended before mock exams."
        else:
            reason = "Strong verified evidence — scheduled for light retention revision."
        result.append((n.id, n.topic_id, n.title_en, n.sample_prompt, reason))
    return result, has_evidence


def create_study_plan(
    db: Session,
    *,
    user: User,
    payload: StudyPlanCreateRequest,
) -> StudyPlanResponse:
    today = date.today()
    try:
        target = date.fromisoformat(payload.examDate)
    except ValueError as exc:
        raise AppError(code="INVALID_DATE", message="Exam date must use YYYY-MM-DD.", status_code=status.HTTP_400_BAD_REQUEST) from exc
    if target < today:
        raise AppError(
            code="PAST_EXAM_DATE",
            message="Exam date cannot be in the past. Choose today or a future date.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    valid_days = sorted({d for d in payload.preferredDays if 0 <= d <= 6})
    if not valid_days:
        valid_days = [0, 1, 2, 3, 4, 5, 6]

    study_dates: list[date] = []
    cur = today
    while cur <= target and len(study_dates) < 60:
        if cur.weekday() in valid_days:
            study_dates.append(cur)
        cur += timedelta(days=1)
    if not study_dates:
        study_dates = [today]

    concepts, used_pers = _pick_concepts_for_plan(db, user=user, requested_topics=payload.topics)
    session_dur = min(payload.sessionMinutes, payload.dailyMinutes)
    sessions_per_day = max(1, payload.dailyMinutes // session_dur)

    now = _utcnow()
    is_hi = payload.language == "hi"
    if not used_pers:
        summary = (
            "पर्याप्त सत्यापित साक्ष्य उपलब्ध नहीं होने के कारण तटस्थ प्रारंभिक अध्ययन योजना बनाई गई है।"
            if is_hi
            else "Neutral diagnostic study schedule created — no weaknesses are invented before verified practice exists."
        )
    else:
        summary = (
            "आपकी सत्यापित Learning DNA प्रोफ़ाइल के आधार पर प्राथमिकता अध्ययन योजना बनाई गई है।"
            if is_hi
            else "Personalized schedule prioritizing verified gaps and prerequisites while respecting your daily time cap."
        )

    plan = StudyPlan(
        public_id=str(uuid4()),
        user_id=user.id,
        title=payload.title.strip(),
        subject=payload.subject,
        exam_date=payload.examDate,
        daily_minutes=payload.dailyMinutes,
        session_minutes=session_dur,
        preferred_days_json=json.dumps(valid_days),
        difficulty_pref=payload.difficultyPref,
        topics_json=json.dumps(payload.topics or sorted({c[1] for c in concepts}), ensure_ascii=False),
        goals_text=payload.goalsText.strip(),
        status="active",
        uses_personalization=used_pers,
        summary_note=summary,
        created_at=now,
        updated_at=now,
    )
    db.add(plan)
    db.flush()

    idx = 0
    for d in study_dates:
        minutes_left = payload.dailyMinutes
        for slot in range(sessions_per_day):
            if minutes_left < 15:
                break
            dur = min(session_dur, minutes_left)
            cid, tid, ctitle, prompt, reason = concepts[idx % len(concepts)]
            is_last_day = d == study_dates[-1] and slot == sessions_per_day - 1
            ttype = "mock_check" if is_last_day else ("neutral_diagnostic" if not used_pers else ("revision" if idx >= len(concepts) else "practice"))
            db.add(
                StudyTask(
                    plan_id=plan.id,
                    scheduled_date=d.isoformat(),
                    topic_id=tid,
                    concept_id=cid,
                    title=(f"Timed mock check · {ctitle}" if is_last_day else ctitle),
                    task_type=ttype,
                    duration_minutes=dur,
                    practice_prompt=prompt,
                    status="pending",
                    reason=reason,
                    order_index=slot,
                )
            )
            minutes_left -= dur
            idx += 1

    db.commit()
    db.refresh(plan)
    return _serialize_plan(plan)


def list_study_plans(db: Session, *, user_id: int) -> list[StudyPlanResponse]:
    plans = list(
        db.scalars(
            select(StudyPlan).where(StudyPlan.user_id == user_id).order_by(StudyPlan.created_at.desc()).limit(20)
        ).all()
    )
    return [_serialize_plan(p) for p in plans]


def update_study_task(
    db: Session,
    *,
    user_id: int,
    plan_public_id: str,
    task_id: int,
    payload: StudyTaskUpdateRequest,
) -> StudyPlanResponse:
    plan = db.scalar(select(StudyPlan).where(StudyPlan.public_id == plan_public_id))
    if plan is None:
        raise AppError(code="NOT_FOUND", message="Study plan not found.", status_code=status.HTTP_404_NOT_FOUND)
    if plan.user_id != user_id:
        raise AppError(code="FORBIDDEN", message="You do not own this study plan.", status_code=status.HTTP_403_FORBIDDEN)
    task = db.get(StudyTask, task_id)
    if task is None or task.plan_id != plan.id:
        raise AppError(code="NOT_FOUND", message="Study task not found.", status_code=status.HTTP_404_NOT_FOUND)

    if payload.status is not None:
        task.status = payload.status
        if payload.status == "completed":
            task.completed_at = _utcnow()
    if payload.scheduledDate is not None:
        task.scheduled_date = payload.scheduledDate
        if payload.status is None:
            task.status = "rescheduled"
    plan.updated_at = _utcnow()
    db.commit()
    db.refresh(plan)
    return _serialize_plan(plan)


def regenerate_study_plan_preserving_completed(
    db: Session,
    *,
    user: User,
    plan_public_id: str,
) -> StudyPlanResponse:
    """Regenerate pending/missed tasks ONLY — completed study records are NEVER deleted or altered."""
    plan = db.scalar(select(StudyPlan).where(StudyPlan.public_id == plan_public_id))
    if plan is None:
        raise AppError(code="NOT_FOUND", message="Study plan not found.", status_code=status.HTTP_404_NOT_FOUND)
    if plan.user_id != user.id:
        raise AppError(code="FORBIDDEN", message="You do not own this study plan.", status_code=status.HTTP_403_FORBIDDEN)

    today = date.today()
    target = max(today, date.fromisoformat(plan.exam_date))
    valid_days = json.loads(plan.preferred_days_json or "[0,1,2,3,4,5,6]")
    topics = json.loads(plan.topics_json or "[]")
    concepts, used_pers = _pick_concepts_for_plan(db, user=user, requested_topics=topics)

    # Keep completed tasks untouched! Reschedule/replace only pending/missed tasks.
    for t in list(plan.tasks):
        if t.status != "completed":
            db.delete(t)
    db.flush()

    study_dates: list[date] = []
    cur = today
    while cur <= target and len(study_dates) < 30:
        if cur.weekday() in valid_days:
            study_dates.append(cur)
        cur += timedelta(days=1)
    if not study_dates:
        study_dates = [today]

    # Respect daily cap minus already-completed minutes on each day
    completed_mins_by_day: dict[str, int] = {}
    for t in plan.tasks:
        if t.status == "completed":
            completed_mins_by_day[t.scheduled_date] = completed_mins_by_day.get(t.scheduled_date, 0) + t.duration_minutes

    idx = 0
    for d in study_dates:
        d_str = d.isoformat()
        left = max(0, plan.daily_minutes - completed_mins_by_day.get(d_str, 0))
        slot = 0
        while left >= plan.session_minutes:
            cid, tid, ctitle, prompt, reason = concepts[idx % len(concepts)]
            db.add(
                StudyTask(
                    plan_id=plan.id,
                    scheduled_date=d_str,
                    topic_id=tid,
                    concept_id=cid,
                    title=ctitle,
                    task_type="neutral_diagnostic" if not used_pers else "practice",
                    duration_minutes=plan.session_minutes,
                    practice_prompt=prompt,
                    status="pending",
                    reason=reason,
                    order_index=slot,
                )
            )
            left -= plan.session_minutes
            slot += 1
            idx += 1

    plan.uses_personalization = used_pers
    plan.updated_at = _utcnow()
    db.commit()
    db.refresh(plan)
    return _serialize_plan(plan)
