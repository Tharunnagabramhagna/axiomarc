"""Exam Readiness — deterministic, evidence-based readiness estimates respecting cold-start & unassessed syllabus gaps."""

from __future__ import annotations

from collections import defaultdict
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.schemas.education import ExamReadinessResponse, TopicReadinessItem
from backend.services.knowledge_taxonomy import CONCEPT_MAP
from database.models import ConceptMastery, ExamSession, LearningEvent, MistakeDNARecord, User

_TOPIC_LABELS = {
    "foundations": "Foundations & Transposition",
    "algebra": "Algebraic Manipulation",
    "linear": "Linear Equations",
    "quadratic": "Quadratic Equations",
    "trigonometry": "Trigonometry",
}


def compute_exam_readiness(
    db: Session,
    *,
    user: User,
    syllabus_topics: list[str] | None = None,
    language: str = "en",
) -> ExamReadinessResponse:
    """Compute honest Exam Readiness strictly from distinct verified problems & independent exams.

    Never claims exam mark prediction. Never emits a precise overall % when major syllabus areas remain unassessed.
    """
    is_hi = language == "hi"
    personalization = bool(getattr(user, "personalization_enabled", True))
    topics = syllabus_topics or ["foundations", "linear", "quadratic", "trigonometry"]

    disclaimer = (
        "सत्यापित अभ्यास साक्ष्य पर आधारित अनुमान — परीक्षा अंकों की भविष्यवाणी नहीं।"
        if is_hi
        else "Estimate based solely on verified practice and independent exam evidence — not a prediction of actual exam marks."
    )

    if not personalization:
        return ExamReadinessResponse(
            usesPersonalization=False,
            hasSufficientOverallEvidence=False,
            overallReadinessPercent=None,
            overallLabel="Personalization disabled" if not is_hi else "व्यक्तिगतकरण बंद है",
            strongTopics=[],
            weakTopics=[],
            unassessedTopics=[_TOPIC_LABELS.get(t, t.title()) for t in topics],
            topics=[
                TopicReadinessItem(
                    topicId=t,
                    topicLabel=_TOPIC_LABELS.get(t, t.title()),
                    status="not_assessed",
                    scorePercent=None,
                    evidenceCount=0,
                    distinctProblems=0,
                    independentExamCount=0,
                    assistedCount=0,
                    recurringMistakes=0,
                    recommendedAction="Re-enable personalization to view evidence-based readiness.",
                )
                for t in topics
            ],
            independentExamSessions=0,
            disclaimer=disclaimer,
            recommendedActions=["Enable adaptive personalization in Learning DNA to compute readiness."],
        )

    mastery_rows = list(db.scalars(select(ConceptMastery).where(ConceptMastery.user_id == user.id)).all())
    by_topic: defaultdict[str, list[ConceptMastery]] = defaultdict(list)
    for row in mastery_rows:
        node = CONCEPT_MAP.get(row.concept_id)
        if node:
            by_topic[node.topic_id].append(row)

    # Separate independent exam events from assisted practice events
    events = list(
        db.scalars(
            select(LearningEvent).where(
                LearningEvent.user_id == user.id,
                LearningEvent.is_verified.is_(True),
            )
        ).all()
    )
    indep_by_topic: defaultdict[str, int] = defaultdict(int)
    assisted_by_topic: defaultdict[str, int] = defaultdict(int)
    for ev in events:
        meta = {}
        try:
            meta = json.loads(ev.metadata_json or "{}")
        except Exception:
            meta = {}
        if meta.get("assessmentKind") == "exam_independent":
            indep_by_topic[ev.topic_id] += 1
        elif ev.hint_used:
            assisted_by_topic[ev.topic_id] += 1

    exam_session_count = int(
        db.scalar(
            select(func.count(ExamSession.id)).where(
                ExamSession.user_id == user.id,
                ExamSession.status.in_(("evaluated", "requires_review", "expired")),
            )
        )
        or 0
    )

    topic_items: list[TopicReadinessItem] = []
    strong: list[str] = []
    weak: list[str] = []
    unassessed: list[str] = []
    scored_values: list[float] = []
    actions: list[str] = []

    for tid in topics:
        tlabel = _TOPIC_LABELS.get(tid, tid.title())
        mrows = by_topic.get(tid, [])
        ev_cnt = sum(r.evidence_count for r in mrows)
        dist_cnt = sum(r.distinct_problems for r in mrows)
        rec_err = sum(r.recurring_mistakes for r in mrows)
        indep_cnt = indep_by_topic.get(tid, 0)
        assist_cnt = assisted_by_topic.get(tid, 0)

        if dist_cnt == 0 and ev_cnt == 0:
            unassessed.append(tlabel)
            topic_items.append(
                TopicReadinessItem(
                    topicId=tid,
                    topicLabel=tlabel,
                    status="not_assessed",
                    scorePercent=None,
                    evidenceCount=0,
                    distinctProblems=0,
                    independentExamCount=indep_cnt,
                    assistedCount=assist_cnt,
                    recurringMistakes=0,
                    recommendedAction=f"Complete 2–3 distinct verified problems in {tlabel}.",
                )
            )
            actions.append(f"Assess baseline readiness in {tlabel}.")
            continue

        if dist_cnt < 2 or ev_cnt < 2:
            unassessed.append(tlabel)
            topic_items.append(
                TopicReadinessItem(
                    topicId=tid,
                    topicLabel=tlabel,
                    status="insufficient_evidence",
                    scorePercent=None,
                    evidenceCount=ev_cnt,
                    distinctProblems=dist_cnt,
                    independentExamCount=indep_cnt,
                    assistedCount=assist_cnt,
                    recurringMistakes=rec_err,
                    recommendedAction=f"Solve more distinct problems in {tlabel} (currently {dist_cnt} unique).",
                )
            )
            actions.append(f"Build diverse problem coverage in {tlabel}.")
            continue

        # Weighted deterministic readiness using distinct-problem mastery score
        valid_scores = [r.mastery_score for r in mrows if r.mastery_score is not None]
        raw_avg = sum(valid_scores) / len(valid_scores) if valid_scores else 0.4
        # Slight conservative cap if zero independent exam attempts or recurring mistakes exist
        if rec_err > 0:
            raw_avg = min(raw_avg, 0.72)
        if assist_cnt > indep_cnt and raw_avg > 0.85:
            raw_avg = 0.85
        pct = round(max(0.0, min(100.0, raw_avg * 100.0)), 1)
        scored_values.append(pct)

        if pct >= 80.0 and dist_cnt >= 3 and rec_err == 0:
            st = "strong_evidence"
            strong.append(tlabel)
            rec = f"Maintain fluency in {tlabel} with timed mock revision."
        else:
            st = "developing"
            weak.append(tlabel)
            rec = f"Focus next practice on {tlabel} (review recurring errors and reduce hint reliance)."
            actions.append(f"Strengthen {tlabel} before final timed mocks.")

        topic_items.append(
            TopicReadinessItem(
                topicId=tid,
                topicLabel=tlabel,
                status=st,  # type: ignore[arg-type]
                scorePercent=pct,
                evidenceCount=ev_cnt,
                distinctProblems=dist_cnt,
                independentExamCount=indep_cnt,
                assistedCount=assist_cnt,
                recurringMistakes=rec_err,
                recommendedAction=rec,
            )
        )

    # Do NOT fabricate an overall percentage when major syllabus areas remain unassessed!
    coverage_ratio = len(scored_values) / max(len(topics), 1)
    has_sufficient_overall = coverage_ratio >= 0.75 and len(scored_values) >= 2
    overall_pct = round(sum(scored_values) / len(scored_values), 1) if has_sufficient_overall else None
    overall_label = (
        ("Strong readiness evidence" if overall_pct >= 80 else "Developing readiness")
        if overall_pct is not None
        else "Insufficient syllabus coverage"
    )
    if not actions:
        actions.append("Continue timed independent mocks to strengthen readiness evidence.")

    return ExamReadinessResponse(
        usesPersonalization=True,
        hasSufficientOverallEvidence=has_sufficient_overall,
        overallReadinessPercent=overall_pct,
        overallLabel=overall_label,
        strongTopics=strong,
        weakTopics=weak,
        unassessedTopics=unassessed,
        topics=topic_items,
        independentExamSessions=exam_session_count,
        disclaimer=disclaimer,
        recommendedActions=actions[:4],
    )
