"""Shared AxiomArc Learning DNA service: events, incremental mastery, Mistake DNA, and adaptive recommendations."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.schemas.learning_dna import (
    AdaptiveRecommendation,
    KnowledgeAtlasNode,
    LearningDNAResponse,
    MistakeDNABucket,
    MistakeTrendPoint,
    TeachingModeItem,
    VerificationProvenance,
)
from backend.services.knowledge_taxonomy import (
    CONCEPT_MAP,
    CONCEPT_NODES,
    TAXONOMY_VERSION,
    TOPIC_LABELS,
    classify_problem_to_concept,
    compute_mastery_state,
    problem_signature,
)
from backend.services.localization import translate_category
from backend.services.teaching_modes import list_teaching_modes, normalize_teaching_mode
from database.models import ConceptMastery, LearningEvent, MistakeDNARecord, User


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def derive_provenance(
    *,
    status_val: str | None,
    outcome: str | None,
    verification: str | None,
    answer_locked: bool = True,
    is_reveal_blocked: bool = False,
) -> VerificationProvenance:
    """Derive authoritative AxiomArc Verified provenance state strictly from backend outcome."""
    if is_reveal_blocked:
        return "answer_locked"
    if status_val == "unverified" or verification == "unverified":
        return "verification_unavailable"
    if status_val == "incorrect" or outcome == "first_incorrect_line":
        return "incorrect_step"
    if outcome == "incomplete_solution" or status_val == "incomplete":
        return "partially_verified"
    if outcome in ("complete_and_correct", "valid_so_far") or status_val == "correct":
        return "sympy_verified"
    return "needs_clarification"


def sanitize_public_line(text: str) -> str:
    """Prevent internal state marker prefixes from ever leaking into public API or replay payloads."""
    if "__STATE__" in text:
        return "[reserved input]"
    return text


def build_step_verdicts(
    lines: list[str],
    *,
    status_val: str,
    first_wrong_line: int | None,
    outcome: str,
    explanation: str | None,
    language: str = "en",
    include_text: bool = True,
) -> list[dict[str, Any]]:
    """Produce honest per-step verdicts without ever labeling post-error dependent steps verified."""
    is_hi = language == "hi"
    verdicts: list[dict[str, Any]] = []
    for idx, raw_text in enumerate(lines, start=1):
        text = sanitize_public_line(raw_text)
        if status_val == "unverified":
            item: dict[str, Any] = {
                "lineNumber": idx,
                "status": "unverified",
                "label": "सत्यापित नहीं किया जा सका" if is_hi else "Unverified",
                "reason": (
                    "यह पंक्ति समर्थित सत्यापन सीमा से बाहर है।"
                    if is_hi
                    else "Outside supported symbolic verification scope."
                ),
            }
        elif status_val == "incorrect" and first_wrong_line is not None:
            if idx < first_wrong_line:
                item = {
                    "lineNumber": idx,
                    "status": "verified",
                    "label": "SymPy द्वारा सत्यापित" if is_hi else "Verified by SymPy",
                    "reason": None,
                }
            elif idx == first_wrong_line:
                item = {
                    "lineNumber": idx,
                    "status": "incorrect",
                    "label": "गलत चरण मिला" if is_hi else "Incorrect step detected",
                    "reason": explanation,
                }
            else:
                item = {
                    "lineNumber": idx,
                    "status": "dependent_on_error",
                    "label": "पिछली गलती पर निर्भर" if is_hi else "Depends on earlier error",
                    "reason": (
                        f"पंक्ति {first_wrong_line} ठीक करने के बाद इस चरण की फिर से जाँच होगी।"
                        if is_hi
                        else f"Fix line {first_wrong_line} first before verifying this line."
                    ),
                }
        else:
            item = {
                "lineNumber": idx,
                "status": "verified",
                "label": "SymPy द्वारा सत्यापित" if is_hi else "Verified by SymPy",
                "reason": (
                    "अंतिम उत्तर अभी अधूरा है।"
                    if (is_hi and outcome == "incomplete_solution" and idx == len(lines))
                    else (
                        "Valid step, but final root set is incomplete."
                        if (outcome == "incomplete_solution" and idx == len(lines))
                        else None
                    )
                ),
            }
        if include_text:
            item["text"] = text
        verdicts.append(item)
    return verdicts


def _mistake_action_hint(category: str, language: str) -> str:
    is_hi = language == "hi"
    actions = {
        "SIGN_ERROR": (
            "दोनों पक्षों से पद हटाने से पहले विपरीत चिह्न स्पष्ट रूप से लिखने का अभ्यास करें।",
            "Write the explicit inverse operation on both sides before simplifying.",
        ),
        "ARITHMETIC_ERROR": (
            "अगले चरण पर जाने से पहले प्रत्येक संख्यात्मक मान को एक बार पुनः जाँचें।",
            "Double-check integer and fraction arithmetic before moving to the next line.",
        ),
        "OPERATION_ERROR": (
            "गुणा किए गए गुणांक के लिए भाग और भाग किए गए मान के लिए गुणा करें।",
            "Match each coefficient with its exact non-zero inverse operation on both sides.",
        ),
        "FACTORING_ERROR": (
            "गुणनखंड लिखने के बाद उन्हें तुरंत गुणा करके मूल द्विघात से मिलान करें।",
            "Multiply your factors back out to confirm both the middle and constant terms.",
        ),
        "EQUIVALENCE_ERROR": (
            "चर वाले पद को न काटें और वर्गमूल लेते समय ± की दोनों शाखाएँ बनाए रखें।",
            "Avoid cancelling variable expressions and keep both branches when factoring or taking roots.",
        ),
        "INCOMPLETE_SOLUTION": (
            "द्विघात समीकरणों में दोनों मूलों (या समान/अवास्तविक निष्कर्ष) को अंतिम रूप में लिखें।",
            "List every valid root (or repeated / no-real-roots conclusion) before finishing.",
        ),
        "UNSUPPORTED_STEP": (
            "मानक बीजगणितीय संकेतन का उपयोग करें ताकि SymPy प्रत्येक चरण सत्यापित कर सके।",
            "Use standard algebraic notation supported by the symbolic checker.",
        ),
    }
    hi_txt, en_txt = actions.get(
        category,
        (
            "प्रत्येक चरण की समतुल्यता जाँचने के लिए क्रमिक अभ्यास जारी रखें।",
            "Practice breaking each transformation into smaller verified steps.",
        ),
    )
    return hi_txt if is_hi else en_txt


def _make_event_key(
    *,
    user_id: int,
    attempt_public_id: str | None,
    request_id: str | None,
    event_type: str,
    prob_sig: str,
    outcome: str,
    lines: list[str] | None,
) -> str:
    if request_id and attempt_public_id:
        raw = f"req:{user_id}:{attempt_public_id}:{request_id}:{event_type}"
    else:
        lines_joined = "|".join(line.strip() for line in (lines or []))
        raw = f"ev:{user_id}:{attempt_public_id or 'none'}:{event_type}:{prob_sig}:{outcome}:{lines_joined}"
    return f"le_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:40]}"


def record_learning_event(
    db: Session,
    *,
    user_id: int,
    attempt_public_id: str | None = None,
    conversation_public_id: str | None = None,
    request_id: str | None = None,
    context_mode: str = "private",
    event_type: str = "step_check",
    problem_text: str = "",
    lines: list[str] | None = None,
    outcome: str,
    is_verified: bool,
    first_wrong_line: int | None = None,
    mistake_category: str | None = None,
    hint_used: bool = False,
    hint_level: int = 0,
    is_completed: bool = False,
    provenance: VerificationProvenance = "sympy_verified",
    metadata: dict[str, Any] | None = None,
) -> LearningEvent | None:
    """Persist an idempotent validated learning event and atomically update rollups.

    Unverified Gemini explanations are stored for trace/provenance visibility ONLY
    and NEVER advance concept mastery or Mistake DNA resolution.
    """
    prob_sig = problem_signature(problem_text)
    event_key = _make_event_key(
        user_id=user_id,
        attempt_public_id=attempt_public_id,
        request_id=request_id,
        event_type=event_type,
        prob_sig=prob_sig,
        outcome=outcome,
        lines=lines,
    )

    existing = db.scalar(
        select(LearningEvent).where(LearningEvent.event_key == event_key)
    )
    if existing is not None:
        return None

    topic_id, concept_id, difficulty = classify_problem_to_concept(
        problem_text,
        lines=lines,
        mistake_category=mistake_category,
    )
    safe_mode = "assignment" if context_mode == "assignment" else "private"
    now = _utcnow()
    clean_meta = json.dumps(metadata or {}, ensure_ascii=False)

    event = LearningEvent(
        event_key=event_key,
        user_id=user_id,
        attempt_public_id=attempt_public_id,
        conversation_public_id=conversation_public_id,
        context_mode=safe_mode,
        event_type=event_type,
        topic_id=topic_id,
        concept_id=concept_id,
        difficulty=difficulty,
        outcome=outcome,
        is_verified=bool(is_verified),
        first_wrong_line=first_wrong_line,
        mistake_category=(mistake_category.strip() if mistake_category else None),
        hint_used=bool(hint_used),
        hint_level=max(0, int(hint_level)),
        is_completed=bool(is_completed),
        provenance=provenance,
        problem_signature=prob_sig,
        metadata_json=clean_meta,
        created_at=now,
    )
    try:
        with db.begin_nested():
            db.add(event)
            db.flush()
    except IntegrityError:
        # Duplicate concurrent request_id or identical event key — safe no-op.
        return None

    # Only SymPy-verified events affect ConceptMastery and MistakeDNARecord.
    if is_verified and event_type in ("step_check", "final_check", "attempt_submit"):
        _update_concept_mastery_incremental(
            db,
            user_id=user_id,
            concept_id=concept_id,
            difficulty=difficulty,
            outcome=outcome,
            hint_used=hint_used,
            prob_sig=prob_sig,
            mistake_category=event.mistake_category,
            now=now,
        )
        _update_mistake_dna_incremental(
            db,
            user_id=user_id,
            topic_id=topic_id,
            concept_id=concept_id,
            outcome=outcome,
            prob_sig=prob_sig,
            mistake_category=event.mistake_category,
            now=now,
        )

    db.commit()
    db.refresh(event)
    return event


def _update_concept_mastery_incremental(
    db: Session,
    *,
    user_id: int,
    concept_id: str,
    difficulty: str,
    outcome: str,
    hint_used: bool,
    prob_sig: str,
    mistake_category: str | None,
    now: datetime,
) -> None:
    row = db.scalar(
        select(ConceptMastery).where(
            ConceptMastery.user_id == user_id,
            ConceptMastery.concept_id == concept_id,
        )
    )
    if row is None:
        row = ConceptMastery(
            user_id=user_id,
            concept_id=concept_id,
            taxonomy_version=TAXONOMY_VERSION,
            state="learning",
            mastery_score=None,
            evidence_count=0,
            distinct_problems=0,
            correct_count=0,
            incorrect_count=0,
            hint_assisted_count=0,
            recent_streak=0,
            recurring_mistakes=0,
            last_difficulty=difficulty,
            last_event_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()

    # Count distinct problem signatures from indexed learning_events (bounded per user & concept)
    distinct_cnt = int(
        db.scalar(
            select(func.count(func.distinct(LearningEvent.problem_signature))).where(
                LearningEvent.user_id == user_id,
                LearningEvent.concept_id == concept_id,
                LearningEvent.is_verified.is_(True),
                LearningEvent.problem_signature != "",
            )
        )
        or 0
    )

    is_success = outcome in ("complete_and_correct", "valid_so_far")
    is_error = outcome in ("first_incorrect_line", "incomplete_solution")

    # Prevent repeated checks of the exact same solved problem from artificially inflating mastery.
    already_credited_success = False
    if is_success and prob_sig:
        prior_success_cnt = int(
            db.scalar(
                select(func.count(LearningEvent.id)).where(
                    LearningEvent.user_id == user_id,
                    LearningEvent.concept_id == concept_id,
                    LearningEvent.problem_signature == prob_sig,
                    LearningEvent.is_verified.is_(True),
                    LearningEvent.outcome.in_(("complete_and_correct", "valid_so_far")),
                )
            )
            or 0
        )
        # Note: current event may already be flushed in this transaction, so > 1 means duplicate problem credit.
        already_credited_success = prior_success_cnt > 1

    if not already_credited_success:
        row.evidence_count += 1
    row.distinct_problems = max(row.distinct_problems, distinct_cnt)
    if is_success and not already_credited_success:
        row.correct_count += 1
        row.recent_streak = (row.recent_streak + 1) if not hint_used else row.recent_streak
    elif is_error:
        row.incorrect_count += 1
        row.recent_streak = 0
    if hint_used and not already_credited_success:
        row.hint_assisted_count += 1
    row.last_difficulty = difficulty
    row.last_event_at = now
    row.updated_at = now

    # Count active recurring mistakes linked to this concept
    rec_cnt = int(
        db.scalar(
            select(func.count(MistakeDNARecord.id)).where(
                MistakeDNARecord.user_id == user_id,
                MistakeDNARecord.last_concept_id == concept_id,
                MistakeDNARecord.status == "recurring",
            )
        )
        or 0
    )
    if mistake_category and is_error:
        rec_cnt = max(rec_cnt, 0)
    row.recurring_mistakes = rec_cnt

    state, score = compute_mastery_state(
        evidence_count=row.evidence_count,
        distinct_problems=row.distinct_problems,
        correct_count=row.correct_count,
        hint_assisted_count=row.hint_assisted_count,
        recent_streak=row.recent_streak,
        recurring_mistakes=row.recurring_mistakes,
        last_difficulty=row.last_difficulty,
    )
    row.state = state
    row.mastery_score = score


def _update_mistake_dna_incremental(
    db: Session,
    *,
    user_id: int,
    topic_id: str,
    concept_id: str,
    outcome: str,
    prob_sig: str,
    mistake_category: str | None,
    now: datetime,
) -> None:
    if outcome == "first_incorrect_line" and mistake_category:
        rec = db.scalar(
            select(MistakeDNARecord).where(
                MistakeDNARecord.user_id == user_id,
                MistakeDNARecord.mistake_category == mistake_category,
            )
        )
        affected_cnt = int(
            db.scalar(
                select(func.count(func.distinct(LearningEvent.problem_signature))).where(
                    LearningEvent.user_id == user_id,
                    LearningEvent.mistake_category == mistake_category,
                    LearningEvent.is_verified.is_(True),
                    LearningEvent.problem_signature != "",
                )
            )
            or 1
        )
        if rec is None:
            rec = MistakeDNARecord(
                user_id=user_id,
                mistake_category=mistake_category,
                occurrence_count=1,
                affected_problems=max(1, affected_cnt),
                last_topic_id=topic_id,
                last_concept_id=concept_id,
                consecutive_clean_after=0,
                status="observed_once",
                first_seen_at=now,
                last_seen_at=now,
                resolved_at=None,
            )
            db.add(rec)
        else:
            rec.occurrence_count += 1
            rec.affected_problems = max(rec.affected_problems, affected_cnt)
            rec.last_topic_id = topic_id
            rec.last_concept_id = concept_id
            rec.consecutive_clean_after = 0
            rec.status = "recurring" if rec.occurrence_count >= 2 else "observed_once"
            rec.last_seen_at = now
            rec.resolved_at = None
        return

    # On a clean verified completion, increment clean streak on related prior mistakes
    if outcome == "complete_and_correct":
        related = list(
            db.scalars(
                select(MistakeDNARecord).where(
                    MistakeDNARecord.user_id == user_id,
                    MistakeDNARecord.status.in_(("observed_once", "recurring", "improving")),
                )
            ).all()
        )
        for rec in related:
            if rec.last_concept_id == concept_id or rec.last_topic_id == topic_id:
                rec.consecutive_clean_after += 1
                if rec.occurrence_count >= 2:
                    if rec.consecutive_clean_after >= 4:
                        rec.status = "resolved"
                        rec.resolved_at = now
                    elif rec.consecutive_clean_after >= 2:
                        rec.status = "improving"
                elif rec.consecutive_clean_after >= 3:
                    rec.status = "resolved"
                    rec.resolved_at = now


def get_personalization_summary_for_prompt(
    db: Session,
    *,
    user_id: int,
    personalization_enabled: bool,
) -> str:
    """Return a concise, privacy-safe summary of verified recurring patterns for Gemini prompt tailoring."""
    if not personalization_enabled:
        return ""
    recurring = list(
        db.scalars(
            select(MistakeDNARecord)
            .where(
                MistakeDNARecord.user_id == user_id,
                MistakeDNARecord.status == "recurring",
            )
            .order_by(MistakeDNARecord.occurrence_count.desc())
            .limit(2)
        ).all()
    )
    if not recurring:
        return ""
    parts = [
        f"{r.mistake_category} ({r.occurrence_count}x across {r.affected_problems} problems)"
        for r in recurring
    ]
    return f"Learner verified recurring patterns: {', '.join(parts)}. Emphasize clarity on these steps without revealing locked answers."


def reset_user_learning_dna(db: Session, *, user_id: int) -> None:
    """Reset derived Learning DNA tables only — NEVER deletes classroom records or attempts."""
    db.execute(delete(LearningEvent).where(LearningEvent.user_id == user_id))
    db.execute(delete(ConceptMastery).where(ConceptMastery.user_id == user_id))
    db.execute(delete(MistakeDNARecord).where(MistakeDNARecord.user_id == user_id))
    db.commit()


def build_learning_dna_dashboard(
    db: Session,
    *,
    user: User,
    language: str = "en",
) -> LearningDNAResponse:
    """Assemble the complete unified Learning DNA response strictly from owned real evidence."""
    is_hi = language == "hi"
    user_id = user.id
    mode = normalize_teaching_mode(getattr(user, "teaching_mode", "socratic"))
    personalization = bool(getattr(user, "personalization_enabled", True))
    since_30d = _utcnow() - timedelta(days=30)

    total_verified = int(
        db.scalar(
            select(func.count(LearningEvent.id)).where(
                LearningEvent.user_id == user_id,
                LearningEvent.is_verified.is_(True),
            )
        )
        or 0
    )
    total_assessed_problems = int(
        db.scalar(
            select(func.count(func.distinct(LearningEvent.problem_signature))).where(
                LearningEvent.user_id == user_id,
                LearningEvent.is_verified.is_(True),
                LearningEvent.problem_signature != "",
            )
        )
        or 0
    )
    verified_complete = int(
        db.scalar(
            select(func.count(func.distinct(LearningEvent.problem_signature))).where(
                LearningEvent.user_id == user_id,
                LearningEvent.is_verified.is_(True),
                LearningEvent.outcome == "complete_and_correct",
                LearningEvent.problem_signature != "",
            )
        )
        or 0
    )

    mastery_rows = {
        r.concept_id: r
        for r in db.scalars(
            select(ConceptMastery).where(ConceptMastery.user_id == user_id)
        ).all()
    }
    mistake_rows = list(
        db.scalars(
            select(MistakeDNARecord)
            .where(MistakeDNARecord.user_id == user_id)
            .order_by(
                MistakeDNARecord.occurrence_count.desc(),
                MistakeDNARecord.last_seen_at.desc(),
            )
        ).all()
    )

    # Trend series over the last 14 active dates (bounded query)
    recent_verified_rows = list(
        db.scalars(
            select(LearningEvent)
            .where(
                LearningEvent.user_id == user_id,
                LearningEvent.created_at >= since_30d,
            )
            .order_by(LearningEvent.created_at.desc(), LearningEvent.id.desc())
            .limit(120)
        ).all()
    )
    daily_err: defaultdict[str, int] = defaultdict(int)
    daily_clean: defaultdict[str, int] = defaultdict(int)
    for ev in recent_verified_rows:
        if not ev.is_verified or ev.created_at is None:
            continue
        day = ev.created_at.strftime("%Y-%m-%d")
        if ev.outcome in ("first_incorrect_line", "incomplete_solution"):
            daily_err[day] += 1
        elif ev.outcome in ("complete_and_correct", "valid_so_far"):
            daily_clean[day] += 1

    trend_days = sorted(set(daily_err.keys()) | set(daily_clean.keys()))[-14:]
    trend_series = [
        MistakeTrendPoint(
            date=d,
            errors=daily_err.get(d, 0),
            cleanChecks=daily_clean.get(d, 0),
        )
        for d in trend_days
    ]

    # Mistake DNA cards with exact denominator transparency
    denom = max(total_assessed_problems, 0)
    mistake_cards: list[MistakeDNABucket] = []
    for r in mistake_rows:
        label = translate_category(r.mistake_category, "hi" if is_hi else "en") or r.mistake_category.replace("_", " ").title()
        evidence_note = (
            f"{denom} मूल्यांकित प्रश्नों में {r.occurrence_count} बार देखा गया ({r.affected_problems} प्रभावित प्रश्न) · पिछला 30 दिन।"
            if is_hi
            else f"{r.occurrence_count} occurrence(s) across {r.affected_problems} affected problem(s) out of {denom} assessed (30-day window)."
        )
        mistake_cards.append(
            MistakeDNABucket(
                category=r.mistake_category,
                label=label,
                occurrenceCount=r.occurrence_count,
                affectedProblems=r.affected_problems,
                totalAssessedProblems=denom,
                observationPeriodDays=30,
                status=r.status,  # type: ignore[arg-type]
                consecutiveCleanAfter=r.consecutive_clean_after,
                lastTopicId=r.last_topic_id,
                lastConceptId=r.last_concept_id,
                recommendedAction=_mistake_action_hint(r.mistake_category, language),
                evidenceNote=evidence_note,
                firstSeenAt=_as_utc(r.first_seen_at) or _utcnow(),
                lastSeenAt=_as_utc(r.last_seen_at) or _utcnow(),
            )
        )

    # Knowledge Atlas DAG nodes
    disclaimer = (
        "सत्यापित अभ्यास साक्ष्य पर आधारित अनुमान — यह परीक्षा प्रदर्शन की गारंटी नहीं है।"
        if is_hi
        else "Estimate based solely on verified practice evidence — not a guarantee of knowledge or exam performance."
    )
    atlas_nodes: list[KnowledgeAtlasNode] = []
    strengths: list[str] = []
    weak_concepts: list[str] = []
    for node in CONCEPT_NODES:
        m = mastery_rows.get(node.id)
        t_label = TOPIC_LABELS.get(node.topic_id, {}).get("hi" if is_hi else "en", node.topic_id)
        title = node.title_hi if is_hi else node.title_en
        summary = node.summary_hi if is_hi else node.summary_en
        state_val = m.state if m is not None else "not_assessed"
        score_val = m.mastery_score if m is not None else None
        if state_val in ("proficient", "strong_evidence"):
            strengths.append(title)
        elif m is not None and m.evidence_count >= 2 and m.incorrect_count > m.correct_count:
            weak_concepts.append(title)
        atlas_nodes.append(
            KnowledgeAtlasNode(
                id=node.id,
                topicId=node.topic_id,
                topicLabel=t_label,
                title=title,
                summary=summary,
                prerequisites=list(node.prerequisites),
                verifierSupported=node.verifier_supported,
                difficulty=node.difficulty,
                state=state_val,  # type: ignore[arg-type]
                masteryScore=score_val,
                evidenceCount=m.evidence_count if m else 0,
                distinctProblems=m.distinct_problems if m else 0,
                correctCount=m.correct_count if m else 0,
                incorrectCount=m.incorrect_count if m else 0,
                hintAssistedCount=m.hint_assisted_count if m else 0,
                recurringMistakes=m.recurring_mistakes if m else 0,
                commonMistakes=list(node.common_mistakes),
                recommendedPracticePrompt=node.sample_prompt,
                disclaimer=disclaimer,
            )
        )

    # Adaptive Recommendations (cold-start safe + respects personalization toggle)
    recommendations: list[AdaptiveRecommendation] = []
    if not personalization or total_verified == 0:
        starter_ids = ("linear_equations", "signed_numbers", "quadratic_factoring")
        for sid in starter_ids:
            node = CONCEPT_MAP[sid]
            recommendations.append(
                AdaptiveRecommendation(
                    id=f"starter:{sid}",
                    conceptId=node.id,
                    topicId=node.topic_id,
                    title=node.title_hi if is_hi else node.title_en,
                    difficulty=node.difficulty,
                    reason=(
                        "व्यक्तिगत सुझाव बंद हैं — सामान्य प्रारंभिक अभ्यास।"
                        if (is_hi and not personalization)
                        else (
                            "Neutral starter recommendation — personalization is paused."
                            if not personalization
                            else (
                                "तटस्थ प्रारंभिक अभ्यास — अभी पर्याप्त सत्यापित साक्ष्य उपलब्ध नहीं है।"
                                if is_hi
                                else "Neutral starter recommendation — no verified learning evidence recorded yet."
                            )
                        )
                    ),
                    practicePrompt=node.sample_prompt,
                    verifiedPrompt=True,
                )
            )
    else:
        seen_concepts: set[str] = set()
        # 1. Target recurring mistakes first
        for mrec in mistake_rows:
            if mrec.status != "recurring" or not mrec.last_concept_id:
                continue
            node = CONCEPT_MAP.get(mrec.last_concept_id)
            if node is None or node.id in seen_concepts:
                continue
            seen_concepts.add(node.id)
            cat_label = translate_category(mrec.mistake_category, "hi" if is_hi else "en") or mrec.mistake_category
            recommendations.append(
                AdaptiveRecommendation(
                    id=f"mistake:{mrec.mistake_category}:{node.id}",
                    conceptId=node.id,
                    topicId=node.topic_id,
                    title=node.title_hi if is_hi else node.title_en,
                    difficulty="foundational" if node.difficulty != "challenge" else "standard",
                    reason=(
                        f"{mrec.affected_problems} प्रश्नों में {cat_label} {mrec.occurrence_count} बार दोहराई गई — लक्षित अभ्यास की सलाह।"
                        if is_hi
                        else f"Recurring {cat_label} ({mrec.occurrence_count}× across {mrec.affected_problems} problem(s)). Practicing foundational steps builds reliability."
                    ),
                    practicePrompt=node.sample_prompt,
                    verifiedPrompt=True,
                    mistakeFocus=mrec.mistake_category,
                )
            )
            if len(recommendations) >= 2:
                break

        # 2. Recommend next unassessed or developing concept whose prerequisites are underway
        for node in CONCEPT_NODES:
            if node.id in seen_concepts:
                continue
            m = mastery_rows.get(node.id)
            if m is None or m.state in ("not_assessed", "learning", "developing"):
                seen_concepts.add(node.id)
                rec_diff = (
                    "challenge"
                    if (m and m.state == "proficient" and m.distinct_problems >= 3)
                    else node.difficulty
                )
                reason = (
                    (
                        f"{node.title_hi} में अभी प्रारंभिक अभ्यास चल रहा है।"
                        if m
                        else "अगले चरण के लिए अनुशंसित सत्यापित अवधारणा।"
                    )
                    if is_hi
                    else (
                        f"Currently {m.state.replace('_', ' ')} with {m.evidence_count} verified check(s) — continue building independent fluency."
                        if m
                        else "Recommended next verified concept along your Knowledge Atlas path."
                    )
                )
                recommendations.append(
                    AdaptiveRecommendation(
                        id=f"concept:{node.id}",
                        conceptId=node.id,
                        topicId=node.topic_id,
                        title=node.title_hi if is_hi else node.title_en,
                        difficulty=rec_diff,  # type: ignore[arg-type]
                        reason=reason,
                        practicePrompt=node.sample_prompt,
                        verifiedPrompt=True,
                    )
                )
                if len(recommendations) >= 4:
                    break

    improving_cats = [r for r in mistake_rows if r.status in ("improving", "resolved")]
    recent_improvement = None
    if improving_cats:
        top = improving_cats[0]
        lbl = translate_category(top.mistake_category, "hi" if is_hi else "en") or top.mistake_category
        recent_improvement = (
            f"{lbl} में सुधार — लगातार {top.consecutive_clean_after} सही सत्यापित हल।"
            if is_hi
            else f"{lbl} is {top.status} ({top.consecutive_clean_after} consecutive clean verified problem(s))."
        )

    recent_events_payload = [
        {
            "id": ev.id,
            "eventType": ev.event_type,
            "conceptId": ev.concept_id,
            "topicId": ev.topic_id,
            "outcome": ev.outcome,
            "isVerified": ev.is_verified,
            "provenance": ev.provenance,
            "mistakeCategory": ev.mistake_category,
            "attemptId": ev.attempt_public_id,
            "createdAt": ev.created_at.isoformat() if ev.created_at else None,
        }
        for ev in recent_verified_rows[:12]
    ]

    return LearningDNAResponse(
        taxonomyVersion=TAXONOMY_VERSION,
        teachingMode=mode,
        personalizationEnabled=personalization,
        hasSufficientEvidence=total_verified >= 2,
        totalVerifiedEvents=total_verified,
        totalAssessedProblems=total_assessed_problems,
        verifiedCompleteCount=verified_complete,
        strengths=strengths[:5],
        weakConcepts=weak_concepts[:5],
        recentImprovement=recent_improvement,
        mistakeDNA=mistake_cards,
        mistakeTrend=trend_series,
        recommendations=recommendations,
        knowledgeAtlas=atlas_nodes,
        teachingModes=[TeachingModeItem(**item) for item in list_teaching_modes(language)],
        recentEvents=recent_events_payload,
        disclaimer=disclaimer,
    )
