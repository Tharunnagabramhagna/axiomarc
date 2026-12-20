"""Classroom Intelligence Heatmap — indexed, privacy-suppressed, private-practice-excluded analytics."""

from __future__ import annotations

from collections import Counter, defaultdict

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.education import ClassroomIntelligenceResponse, HeatmapCell
from database.models import Assignment, Attempt, Class, LearningEvent, Membership, StepCheck

_SMALL_GROUP_THRESHOLD = 3
_TOPICS = (
    ("foundations", "Foundations & Signs"),
    ("linear", "Linear Equations"),
    ("quadratic", "Quadratic Equations"),
    ("algebra", "Algebraic Manipulation"),
)


def build_classroom_intelligence(
    db: Session,
    *,
    teacher_id: int,
    class_public_id: str,
    assignment_id: str | None = None,
) -> ClassroomIntelligenceResponse:
    """Compute bounded, SQL-aggregated heatmap for classrooms up to 1,000+ students."""
    cls = db.scalar(select(Class).where(Class.public_id == class_public_id))
    if cls is None:
        raise AppError(code="NOT_FOUND", message="Classroom not found.", status_code=status.HTTP_404_NOT_FOUND)
    if cls.teacher_id != teacher_id:
        raise AppError(code="FORBIDDEN", message="You do not own this classroom.", status_code=status.HTTP_403_FORBIDDEN)

    enrolled_cnt = int(
        db.scalar(select(func.count(Membership.id)).where(Membership.class_id == cls.id)) or 0
    )

    # STRICTLY aggregate classroom assignment attempts only (NEVER private practice!)
    att_stmt = (
        select(Attempt.id, Attempt.public_id, Attempt.student_id, Attempt.assignment_id, Attempt.status)
        .join(Assignment, Assignment.id == Attempt.assignment_id)
        .where(
            Assignment.class_id == cls.id,
            Attempt.mode == "assignment",
        )
    )
    if assignment_id:
        assign_row = db.scalar(select(Assignment).where(Assignment.public_id == assignment_id, Assignment.class_id == cls.id))
        if assign_row is not None:
            att_stmt = att_stmt.where(Attempt.assignment_id == assign_row.id)
    attempts = list(db.execute(att_stmt).all())

    distinct_submitted_students = len({a.student_id for a in attempts if a.status == "submitted"})
    completion_pct = (
        round((distinct_submitted_students / enrolled_cnt) * 100.0, 1)
        if enrolled_cnt > 0 and attempts
        else None
    )

    # Indexed SQL aggregation of StepCheck misconceptions ONLY for mode='assignment'
    misc_rows = list(
        db.execute(
            select(
                StepCheck.misconception_category,
                func.count(StepCheck.id),
                func.count(func.distinct(Attempt.student_id)),
            )
            .join(Attempt, Attempt.id == StepCheck.attempt_id)
            .join(Assignment, Assignment.id == Attempt.assignment_id)
            .where(
                Assignment.class_id == cls.id,
                Attempt.mode == "assignment",
                StepCheck.misconception_category.is_not(None),
            )
            .group_by(StepCheck.misconception_category)
        ).all()
    )

    top_misconceptions: list[dict[str, object]] = []
    for cat, cnt, stu_cnt in misc_rows:
        if int(stu_cnt) >= _SMALL_GROUP_THRESHOLD:
            top_misconceptions.append(
                {
                    "category": str(cat),
                    "count": int(cnt),
                    "distinctStudents": int(stu_cnt),
                }
            )
    top_misconceptions.sort(key=lambda x: int(x["count"]), reverse=True)

    # Topic heatmap aggregated via LearningEvent joined strictly to class assignment attempts (excludes private!)
    attempt_pubs = [a.public_id for a in attempts]
    by_topic_obs: defaultdict[str, int] = defaultdict(int)
    by_topic_ok: defaultdict[str, int] = defaultdict(int)
    by_topic_err: defaultdict[str, int] = defaultdict(int)
    by_topic_students: defaultdict[str, set[int]] = defaultdict(set)
    by_topic_misc: defaultdict[str, Counter[str]] = defaultdict(Counter)

    if attempt_pubs:
        # Process in safe bounded chunks for SQLite/PG parameter limits at 1,000-student scale
        for i in range(0, len(attempt_pubs), 400):
            chunk = attempt_pubs[i : i + 400]
            ev_rows = list(
                db.execute(
                    select(
                        LearningEvent.topic_id,
                        LearningEvent.user_id,
                        LearningEvent.outcome,
                        LearningEvent.mistake_category,
                    ).where(
                        LearningEvent.context_mode == "assignment",
                        LearningEvent.is_verified.is_(True),
                        LearningEvent.attempt_public_id.in_(chunk),
                    )
                ).all()
            )
            for tid, uid, outcome, mcat in ev_rows:
                by_topic_obs[tid] += 1
                by_topic_students[tid].add(int(uid))
                if outcome in ("complete_and_correct", "valid_so_far"):
                    by_topic_ok[tid] += 1
                elif outcome in ("first_incorrect_line", "incomplete_solution"):
                    by_topic_err[tid] += 1
                    if mcat:
                        by_topic_misc[tid][str(mcat)] += 1

    cells: list[HeatmapCell] = []
    priorities: list[str] = []
    for tid, tlabel in _TOPICS:
        obs = by_topic_obs.get(tid, 0)
        stu_n = len(by_topic_students.get(tid, set()))
        ok_n = by_topic_ok.get(tid, 0)
        err_n = by_topic_err.get(tid, 0)
        if obs == 0:
            cells.append(
                HeatmapCell(
                    topicId=tid,
                    topicLabel=tlabel,
                    status="no_evidence",
                    observationCount=0,
                    distinctStudents=0,
                    correctCount=0,
                    incorrectCount=0,
                    accuracyPercent=None,
                    suppressed=False,
                    commonMistake=None,
                )
            )
        elif stu_n < _SMALL_GROUP_THRESHOLD:
            cells.append(
                HeatmapCell(
                    topicId=tid,
                    topicLabel=tlabel,
                    status="insufficient_evidence",
                    observationCount=obs,
                    distinctStudents=stu_n,
                    correctCount=0,
                    incorrectCount=0,
                    accuracyPercent=None,
                    suppressed=True,
                    commonMistake=None,
                )
            )
        else:
            acc = round((ok_n / max(ok_n + err_n, 1)) * 100.0, 1)
            st = "strong_performance" if acc >= 80.0 else "developing"
            top_m = by_topic_misc[tid].most_common(1)[0][0] if by_topic_misc[tid] else None
            if st == "developing":
                priorities.append(f"Review {tlabel} ({acc}% verified accuracy across {stu_n} students).")
            cells.append(
                HeatmapCell(
                    topicId=tid,
                    topicLabel=tlabel,
                    status=st,  # type: ignore[arg-type]
                    observationCount=obs,
                    distinctStudents=stu_n,
                    correctCount=ok_n,
                    incorrectCount=err_n,
                    accuracyPercent=acc,
                    suppressed=False,
                    commonMistake=top_m,
                )
            )

    if not priorities:
        priorities.append("Aggregate priorities will appear once at least 3 distinct students submit verified classwork.")

    return ClassroomIntelligenceResponse(
        classId=cls.public_id,
        className=cls.name,
        enrolledStudents=enrolled_cnt,
        smallGroupThreshold=_SMALL_GROUP_THRESHOLD,
        excludesPrivatePractice=True,
        completionRatePercent=completion_pct,
        cells=cells,
        topMisconceptions=top_misconceptions[:8],
        teachingPriorities=priorities[:4],
        disclaimer=f"Small groups fewer than {_SMALL_GROUP_THRESHOLD} distinct students are suppressed for privacy. Private practice is always excluded.",
    )
