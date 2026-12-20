"""Owner-isolated personal AI practice analytics service (never touches classroom student data)."""

from __future__ import annotations

from collections import Counter, defaultdict
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.schemas.chat import (
    PersonalPracticeAnalyticsResponse,
    PracticeActivityPoint,
    PracticeMetricBucket,
)
from backend.services.localization import translate_category
from database.models import Attempt, Conversation, StepCheck


def _infer_topic(problem_text: str) -> str:
    lower = (problem_text or "").lower()
    if any(tok in lower for tok in ("x²", "x^2", "x**2", "quadratic", "discriminant")):
        return "quadratic_equations"
    if "=" in lower and ("x" in lower or "y" in lower or "n" in lower):
        return "linear_equations"
    if any(tok in lower for tok in ("√", "sqrt", "exponent", "power")):
        return "radicals_and_powers"
    if any(tok in lower for tok in ("/", "fraction", "ratio")):
        return "fractions_and_ratios"
    return "general_algebra"


_TOPIC_LABELS = {
    "en": {
        "linear_equations": "Linear equations",
        "quadratic_equations": "Quadratic equations",
        "radicals_and_powers": "Radicals & exponents",
        "fractions_and_ratios": "Fractions & ratios",
        "general_algebra": "General algebra",
    },
    "hi": {
        "linear_equations": "रैखिक समीकरण",
        "quadratic_equations": "द्विघात समीकरण",
        "radicals_and_powers": "करणी और घातांक",
        "fractions_and_ratios": "भिन्न और अनुपात",
        "general_algebra": "सामान्य बीजगणित",
    },
}


def compute_personal_practice_analytics(
    db: Session,
    *,
    user_id: int,
    language: str = "en",
) -> PersonalPracticeAnalyticsResponse:
    """Aggregate analytics strictly from user's own mode='private' attempts and chats."""
    attempts = list(
        db.scalars(
            select(Attempt)
            .where(
                Attempt.student_id == user_id,
                Attempt.mode == "private",
                Attempt.assignment_id.is_(None),
            )
            .order_by(Attempt.updated_at.desc(), Attempt.id.desc())
        ).all()
    )

    conv_count = int(
        db.scalar(
            select(func.count(Conversation.id)).where(
                Conversation.owner_id == user_id,
                Conversation.mode == "private",
            )
        )
        or 0
    )

    attempt_ids = [a.id for a in attempts]
    checks: list[StepCheck] = []
    if attempt_ids:
        checks = list(
            db.scalars(
                select(StepCheck)
                .where(StepCheck.attempt_id.in_(attempt_ids))
                .order_by(StepCheck.checked_at.asc(), StepCheck.id.asc())
            ).all()
        )

    attempt_outcomes: dict[int, str] = {}
    mistake_counts: Counter[str] = Counter()
    daily_checks: defaultdict[str, int] = defaultdict(int)
    daily_attempts: defaultdict[str, int] = defaultdict(int)
    total_checks = 0
    correct_checks = 0

    for a in attempts:
        if a.created_at is not None:
            daily_attempts[a.created_at.strftime("%Y-%m-%d")] += 1

    for chk in checks:
        total_checks += 1
        if chk.checked_at is not None:
            daily_checks[chk.checked_at.strftime("%Y-%m-%d")] += 1

        parsed_resp: dict[str, Any] = {}
        try:
            raw = json.loads(chk.submitted_step or "{}")
            if isinstance(raw, dict) and isinstance(raw.get("response"), dict):
                parsed_resp = raw["response"]
        except (json.JSONDecodeError, TypeError):
            parsed_resp = {}

        outcome = str(parsed_resp.get("outcome") or "")
        status_val = str(parsed_resp.get("status") or "")
        category = parsed_resp.get("category") or chk.misconception_category

        if chk.is_correct or status_val == "correct" or outcome in (
            "complete_and_correct",
            "valid_so_far",
        ):
            correct_checks += 1
        if outcome:
            attempt_outcomes[chk.attempt_id] = outcome
        if isinstance(category, str) and category.strip() and status_val != "correct":
            mistake_counts[category.strip()] += 1

    verified_correct_solutions = sum(
        1 for out in attempt_outcomes.values() if out == "complete_and_correct"
    )
    problems_completed = sum(
        1 for a in attempts if a.status in ("submitted", "completed")
    )

    topic_counts: Counter[str] = Counter()
    recent_problems: list[dict[str, Any]] = []
    for a in attempts:
        ptext = a.confirmed_problem_text or a.extracted_problem_text or a.problem_text or ""
        topic_key = _infer_topic(ptext)
        topic_counts[topic_key] += 1
        if len(recent_problems) < 10:
            recent_problems.append(
                {
                    "id": a.public_id or str(a.id),
                    "problemText": ptext,
                    "topic": topic_key,
                    "status": a.status,
                    "attemptCount": a.attempt_count,
                    "latestOutcome": attempt_outcomes.get(a.id),
                    "updatedAt": a.updated_at.isoformat() if a.updated_at else None,
                }
            )

    all_dates = sorted(set(daily_attempts.keys()) | set(daily_checks.keys()))[-14:]
    activity_series = [
        PracticeActivityPoint(
            date=day,
            attempts=daily_attempts.get(day, 0),
            checks=daily_checks.get(day, 0),
        )
        for day in all_dates
    ]

    mistake_buckets = [
        PracticeMetricBucket(
            key=cat,
            label=translate_category(cat, language) or cat.replace("_", " ").title(),
            count=cnt,
        )
        for cat, cnt in mistake_counts.most_common(6)
    ]

    lang_topics = _TOPIC_LABELS.get("hi" if language == "hi" else "en", _TOPIC_LABELS["en"])
    topic_buckets = [
        PracticeMetricBucket(
            key=topic,
            label=lang_topics.get(topic, topic.replace("_", " ").title()),
            count=cnt,
        )
        for topic, cnt in topic_counts.most_common(6)
    ]

    accuracy = (
        round((correct_checks / total_checks) * 100.0, 1) if total_checks > 0 else 0.0
    )

    return PersonalPracticeAnalyticsResponse(
        problemsAttempted=len(attempts),
        problemsCompleted=problems_completed,
        verifiedCorrectSolutions=verified_correct_solutions,
        totalChecks=total_checks,
        accuracyRate=accuracy,
        conversationsCount=conv_count,
        activityOverTime=activity_series,
        mistakeCategories=mistake_buckets,
        topicBreakdown=topic_buckets,
        recentProblems=recent_problems,
    )
