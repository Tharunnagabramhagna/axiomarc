"""ArcAchievements — evidence-backed, anti-inflation, idempotent learning milestones."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.schemas.premium import AchievementItem
from database.models import (
    ConceptMastery,
    ExamSession,
    LearningEvent,
    MistakeDNARecord,
    UserAchievement,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def evaluate_and_sync_achievements(db: Session, *, user_id: int) -> list[AchievementItem]:
    """Compute progress & award qualifying milestones idempotently from VERIFIED records ONLY.

    Never awards achievements for repeated identical problems, API retries, AI regenerations,
    unverified Gemini explanations, or open-tab focus time.
    """
    verified_complete_distinct = int(
        db.scalar(
            select(func.count(func.distinct(LearningEvent.problem_signature))).where(
                LearningEvent.user_id == user_id,
                LearningEvent.is_verified.is_(True),
                LearningEvent.is_completed.is_(True),
                LearningEvent.problem_signature != "",
            )
        )
        or 0
    )
    independent_complete_distinct = int(
        db.scalar(
            select(func.count(func.distinct(LearningEvent.problem_signature))).where(
                LearningEvent.user_id == user_id,
                LearningEvent.is_verified.is_(True),
                LearningEvent.is_completed.is_(True),
                LearningEvent.hint_used.is_(False),
                LearningEvent.problem_signature != "",
            )
        )
        or 0
    )
    algebra_distinct = int(
        db.scalar(
            select(func.count(func.distinct(LearningEvent.problem_signature))).where(
                LearningEvent.user_id == user_id,
                LearningEvent.is_verified.is_(True),
                LearningEvent.topic_id.in_(("algebra", "linear", "quadratic")),
                LearningEvent.problem_signature != "",
            )
        )
        or 0
    )
    improved_mistakes = int(
        db.scalar(
            select(func.count(MistakeDNARecord.id)).where(
                MistakeDNARecord.user_id == user_id,
                MistakeDNARecord.status.in_(("improving", "resolved")),
            )
        )
        or 0
    )
    distinct_active_days = int(
        db.scalar(
            select(func.count(func.distinct(func.date(LearningEvent.created_at)))).where(
                LearningEvent.user_id == user_id,
                LearningEvent.is_verified.is_(True),
            )
        )
        or 0
    )
    strong_concepts = int(
        db.scalar(
            select(func.count(ConceptMastery.id)).where(
                ConceptMastery.user_id == user_id,
                ConceptMastery.state == "strong_evidence",
            )
        )
        or 0
    )
    completed_exams = int(
        db.scalar(
            select(func.count(ExamSession.id)).where(
                ExamSession.user_id == user_id,
                ExamSession.status.in_(("evaluated", "requires_review", "expired")),
            )
        )
        or 0
    )

    specs = [
        ("first_step", "First Step", "Complete your first SymPy-verified problem.", "1 distinct verified complete problem", verified_complete_distinct, 1),
        ("independent_thinker", "Independent Thinker", "Solve a qualifying problem without hints.", "1 distinct independent verified solution", independent_complete_distinct, 1),
        ("algebra_explorer", "Algebra Explorer", "Build breadth across algebra, linear, and quadratic problems.", "5 distinct verified algebra problems", algebra_distinct, 5),
        ("error_breaker", "Error Breaker", "Turn a recurring mistake pattern into improving or resolved.", "1 improved or resolved Mistake DNA pattern", improved_mistakes, 1),
        ("consistent_learner", "Consistent Learner", "Practice verified mathematics across multiple days.", "3 distinct active days with verified checks", distinct_active_days, 3),
        ("concept_master", "Concept Master", "Reach strong evidence on a concept (>=4 distinct problems).", "1 concept at strong_evidence state", strong_concepts, 1),
        ("exam_finisher", "Exam Finisher", "Complete and submit a server-timed mock examination.", "1 submitted mock or published exam", completed_exams, 1),
        ("learning_journey", "Learning Journey", "Reach 10 distinct verified completed solutions.", "10 distinct verified completions", verified_complete_distinct, 10),
    ]

    existing = {
        r.achievement_id: r
        for r in db.scalars(select(UserAchievement).where(UserAchievement.user_id == user_id)).all()
    }
    now = _utcnow()
    items: list[AchievementItem] = []
    for aid, title, desc, rule, cur, target in specs:
        row = existing.get(aid)
        if row is None and cur >= target:
            note = f"Qualified with {cur}/{target} verified evidence."
            new_row = UserAchievement(
                user_id=user_id,
                achievement_id=aid,
                evidence_note=note,
                awarded_at=now,
            )
            try:
                with db.begin_nested():
                    db.add(new_row)
                    db.flush()
                row = new_row
            except IntegrityError:
                row = db.scalar(
                    select(UserAchievement).where(
                        UserAchievement.user_id == user_id,
                        UserAchievement.achievement_id == aid,
                    )
                )
        items.append(
            AchievementItem(
                id=aid,
                title=title,
                description=desc,
                rule=rule,
                unlocked=(row is not None),
                progressCurrent=min(cur, target),
                progressTarget=target,
                evidenceNote=row.evidence_note if row is not None else None,
                awardedAt=row.awarded_at if row is not None else None,
            )
        )
    db.commit()
    return items
