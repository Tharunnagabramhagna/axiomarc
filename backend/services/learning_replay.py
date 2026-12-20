"""Immutable Learning Replay service (Feature 36) built from persisted Attempt/StepCheck/LearningEvent history."""

from __future__ import annotations

import json
from typing import Any

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.learning_dna import (
    ReplayAttemptSummary,
    ReplayDetailResponse,
    ReplayTimelineEvent,
)
from backend.services.learning_dna_service import (
    derive_provenance,
    sanitize_public_line,
)
from backend.services.localization import translate_category
from database.models import Attempt, LearningEvent, StepCheck


def list_replay_attempts(
    db: Session,
    *,
    user_id: int,
    limit: int = 30,
) -> list[ReplayAttemptSummary]:
    """List owned attempts with chronological check counts for Learning Replay."""
    attempts = list(
        db.scalars(
            select(Attempt)
            .where(Attempt.student_id == user_id)
            .order_by(Attempt.updated_at.desc(), Attempt.id.desc())
            .limit(min(max(limit, 1), 50))
        ).all()
    )
    if not attempts:
        return []

    att_ids = [a.id for a in attempts]
    check_rows = list(
        db.scalars(
            select(StepCheck)
            .where(StepCheck.attempt_id.in_(att_ids))
            .order_by(StepCheck.checked_at.asc(), StepCheck.id.asc())
        ).all()
    )

    counts: dict[int, int] = {}
    mistakes: dict[int, int] = {}
    latest_outcome: dict[int, str] = {}
    for chk in check_rows:
        counts[chk.attempt_id] = counts.get(chk.attempt_id, 0) + 1
        parsed: dict[str, Any] = {}
        try:
            raw = json.loads(chk.submitted_step or "{}")
            if isinstance(raw, dict) and isinstance(raw.get("response"), dict):
                parsed = raw["response"]
        except (json.JSONDecodeError, TypeError):
            parsed = {}
        out = str(parsed.get("outcome") or "")
        st = str(parsed.get("status") or "")
        if out:
            latest_outcome[chk.attempt_id] = out
        if st == "incorrect" or out == "first_incorrect_line":
            mistakes[chk.attempt_id] = mistakes.get(chk.attempt_id, 0) + 1

    summaries: list[ReplayAttemptSummary] = []
    for a in attempts:
        ptext = a.confirmed_problem_text or a.extracted_problem_text or a.problem_text or ""
        summaries.append(
            ReplayAttemptSummary(
                attemptId=a.public_id or str(a.id),
                mode="class" if a.mode == "assignment" else "private",
                problemText=ptext,
                status=a.status,
                attemptCount=a.attempt_count,
                answerLocked=bool(a.answer_locked),
                eventCount=counts.get(a.id, 0),
                mistakeCount=mistakes.get(a.id, 0),
                latestOutcome=latest_outcome.get(a.id),
                updatedAt=a.updated_at,
            )
        )
    return summaries


def get_attempt_replay(
    db: Session,
    *,
    user_id: int,
    attempt_ref: str,
    language: str = "en",
) -> ReplayDetailResponse:
    """Return strictly owner-isolated immutable chronological replay timeline for one attempt."""
    is_hi = language == "hi"
    attempt = db.scalar(select(Attempt).where(Attempt.public_id == attempt_ref))
    if attempt is None and attempt_ref.isdigit():
        attempt = db.get(Attempt, int(attempt_ref))
    if attempt is None:
        raise AppError(
            code="ATTEMPT_NOT_FOUND",
            message="Attempt not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if attempt.student_id != user_id:
        raise AppError(
            code="FORBIDDEN",
            message="You do not have permission to view this learning replay.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    checks = list(
        db.scalars(
            select(StepCheck)
            .where(StepCheck.attempt_id == attempt.id)
            .order_by(StepCheck.checked_at.asc(), StepCheck.id.asc())
        ).all()
    )
    events = list(
        db.scalars(
            select(LearningEvent)
            .where(
                LearningEvent.user_id == user_id,
                LearningEvent.attempt_public_id == (attempt.public_id or str(attempt.id)),
            )
            .order_by(LearningEvent.created_at.asc(), LearningEvent.id.asc())
        ).all()
    )

    timeline: list[ReplayTimelineEvent] = []
    for seq, chk in enumerate(checks, start=1):
        parsed_resp: dict[str, Any] = {}
        stored_lines: Any = None
        try:
            raw = json.loads(chk.submitted_step or "{}")
            if isinstance(raw, dict) and isinstance(raw.get("response"), dict):
                parsed_resp = raw["response"]
                stored_lines = raw.get("checkedLines")
        except (json.JSONDecodeError, TypeError):
            parsed_resp = {}

        st = str(parsed_resp.get("status") or ("correct" if chk.is_correct else "incorrect"))
        out = str(parsed_resp.get("outcome") or "")
        cat = parsed_resp.get("category") or chk.misconception_category
        ver_str = str(parsed_resp.get("verification") or "symbolic")
        prov = derive_provenance(
            status_val=st,
            outcome=out or None,
            verification=ver_str,
            answer_locked=bool(attempt.answer_locked),
        )
        # Never leak locked answers in historical replay text
        hint_val = chk.hint or parsed_resp.get("hint")
        expl_val = parsed_resp.get("explanation")
        lines_val: list[str] = []
        if isinstance(stored_lines, list):
            lines_val = [sanitize_public_line(str(x)) for x in stored_lines]
        elif isinstance(parsed_resp.get("checkedLines"), list):
            lines_val = [sanitize_public_line(str(x)) for x in parsed_resp["checkedLines"]]
        elif isinstance(chk.submitted_step, str) and not chk.submitted_step.startswith("{"):
            lines_val = [sanitize_public_line(chk.submitted_step)]

        timeline.append(
            ReplayTimelineEvent(
                id=f"chk-{chk.id}",
                source="recorded_check",
                timestamp=chk.checked_at,
                stepLabel=(f"जाँच #{seq}" if is_hi else f"Check #{seq}"),
                workingLines=lines_val,
                outcome=out or st,
                provenance=prov,
                firstWrongLine=parsed_resp.get("firstWrongLine") or (chk.step_number if st == "incorrect" else None),
                mistakeCategory=cat if st != "correct" else None,
                mistakeCategoryLabel=(
                    translate_category(str(cat), "hi" if is_hi else "en")
                    if (cat and st != "correct")
                    else None
                ),
                hint=str(hint_val) if hint_val else None,
                explanation=str(expl_val) if expl_val else None,
                attemptNumber=parsed_resp.get("attemptCount"),
            )
        )

    # Include any recorded LearningEvents not already represented by a check
    if not timeline and events:
        for seq, ev in enumerate(events, start=1):
            timeline.append(
                ReplayTimelineEvent(
                    id=f"ev-{ev.id}",
                    source="recorded_event",
                    timestamp=ev.created_at,
                    stepLabel=(f"घटना #{seq}" if is_hi else f"Event #{seq}"),
                    workingLines=[],
                    outcome=ev.outcome,
                    provenance=ev.provenance,  # type: ignore[arg-type]
                    firstWrongLine=ev.first_wrong_line,
                    mistakeCategory=ev.mistake_category,
                    mistakeCategoryLabel=translate_category(
                        ev.mistake_category, "hi" if is_hi else "en"
                    ),
                    attemptNumber=seq,
                )
            )

    if not timeline:
        summary_note = (
            "इस प्रयास के लिए अभी कोई ऐतिहासिक जाँच दर्ज नहीं की गई है। हम अनुपलब्ध इतिहास नहीं गढ़ते।"
            if is_hi
            else "No historical verification checks were recorded for this attempt yet. Missing history is never fabricated."
        )
    else:
        err_cnt = sum(1 for item in timeline if item.provenance == "incorrect_step")
        ok_cnt = sum(1 for item in timeline if item.outcome == "complete_and_correct")
        summary_note = (
            f"{len(timeline)} दर्ज जाँचों का अपरिवर्तनीय क्रम ({err_cnt} त्रुटि चरण, {ok_cnt} पूर्ण सही हल)।"
            if is_hi
            else f"Immutable chronological replay of {len(timeline)} recorded check(s) ({err_cnt} incorrect check(s), {ok_cnt} verified completion(s))."
        )

    ptext = attempt.confirmed_problem_text or attempt.extracted_problem_text or attempt.problem_text or ""
    return ReplayDetailResponse(
        attemptId=attempt.public_id or str(attempt.id),
        mode="class" if attempt.mode == "assignment" else "private",
        problemText=ptext,
        status=attempt.status,
        answerLocked=bool(attempt.answer_locked),
        timeline=timeline,
        summaryNote=summary_note,
    )
