"""Exam Studio service — server-timed mocks, immutable snapshots, strict lock & idempotent submission."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
from typing import Any
from uuid import uuid4

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.schemas.education import (
    CriterionMark,
    ExamCreateRequest,
    ExamDefinitionResponse,
    ExamQuestionPublic,
    ExamResponseSaveRequest,
    ExamResponseView,
    ExamSessionResponse,
    RubricCriterion,
    _decimal_to_float,
)
from backend.services.learning_dna_service import record_learning_event
from backend.services.question_vault_service import (
    _deterministic_question_candidates,
    _default_concept_for_topic,
    validate_rubric,
    verify_question_answer,
)
from backend.schemas.education import QuestionGenerateRequest
from backend.services.smart_marking_service import evaluate_response_with_rubric
from database.models import (
    Class,
    ExamDefinition,
    ExamQuestionSnapshot,
    ExamResponse,
    ExamSession,
    Membership,
    QuestionItem,
)

_ZERO = Decimal("0.00")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _q2(value: float | Decimal | int | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def get_active_exam_locked_problems(db: Session, *, user_id: int) -> list[str]:
    """Return ALL equation/prompt texts for currently active protected exam sessions (stripping prose)."""
    import re as _re

    now = _utcnow()
    rows = list(
        db.scalars(
            select(ExamQuestionSnapshot.prompt_text)
            .join(ExamDefinition, ExamDefinition.id == ExamQuestionSnapshot.exam_id)
            .join(ExamSession, ExamSession.exam_id == ExamDefinition.id)
            .where(
                ExamSession.user_id == user_id,
                ExamSession.status == "in_progress",
                ExamSession.expires_at > now,
                ExamDefinition.mode.in_(("timed_mock", "published_assessment")),
            )
            .limit(60)
        ).all()
    )
    out: list[str] = []
    for r in rows:
        txt = (r or "").strip()
        if not txt:
            continue
        out.append(txt)
        m = _re.search(r"([0-9a-zA-Z𝑥²³+\-*/^().\s−×÷]+=[0-9a-zA-Z𝑥²³+\-*/^().\s−×÷]+)", txt)
        if m:
            eq_txt = m.group(1).strip()
            if eq_txt and eq_txt not in out:
                out.append(eq_txt)
    return out


def _serialize_exam_def(
    exam: ExamDefinition,
    *,
    include_answer_keys: bool,
    class_public_id: str | None = None,
) -> ExamDefinitionResponse:
    snaps = sorted(exam.questions, key=lambda q: q.order_index)
    return ExamDefinitionResponse(
        id=exam.public_id,
        title=exam.title,
        subject=exam.subject,
        gradeLevel=exam.grade_level,
        topics=json.loads(exam.topics_json or "[]"),
        difficulty=exam.difficulty,
        mode=exam.mode,
        status=exam.status,
        durationMinutes=exam.duration_minutes,
        totalMarks=_decimal_to_float(exam.total_marks) or 0.0,
        hintsAllowed=bool(exam.hints_allowed),
        revealAfterSubmit=bool(exam.reveal_after_submit),
        classId=class_public_id,
        questionCount=len(snaps),
        questions=[
            ExamQuestionPublic(
                snapshotId=s.id,
                orderIndex=s.order_index,
                promptText=s.prompt_text,
                questionType=s.question_type,
                options=json.loads(s.options_json or "[]"),
                topicId=s.topic_id,
                conceptId=s.concept_id,
                difficulty=s.difficulty,
                maxMarks=_decimal_to_float(s.max_marks) or 0.0,
                verificationStatus=s.verification_status,
                expectedAnswer=s.expected_answer if include_answer_keys else None,
                rubric=(
                    [RubricCriterion(**r) for r in json.loads(s.rubric_json or "[]")]
                    if include_answer_keys
                    else []
                ),
            )
            for s in snaps
        ],
        createdAt=exam.created_at,
        publishedAt=exam.published_at,
    )


def create_exam_definition(
    db: Session,
    *,
    owner_id: int,
    owner_role: str,
    payload: ExamCreateRequest,
) -> ExamDefinitionResponse:
    if payload.mode == "published_assessment" and owner_role != "teacher":
        raise AppError(
            code="FORBIDDEN",
            message="Only teachers can create published class assessments.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    class_pk: int | None = None
    class_public_id: str | None = None
    if payload.classId:
        cls = db.scalar(select(Class).where(Class.public_id == payload.classId))
        if cls is None or cls.teacher_id != owner_id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not own the specified classroom.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        class_pk = cls.id
        class_public_id = cls.public_id

    snapshots_data: list[dict[str, Any]] = []
    if payload.questionIds:
        q_rows = list(
            db.scalars(
                select(QuestionItem).where(QuestionItem.public_id.in_(payload.questionIds))
            ).all()
        )
        by_pub = {q.public_id: q for q in q_rows}
        seen_hashes: set[str] = set()
        for qid in payload.questionIds:
            q = by_pub.get(qid)
            if q is None:
                raise AppError(code="NOT_FOUND", message=f"Question {qid} not found.", status_code=status.HTTP_404_NOT_FOUND)
            if q.owner_id != owner_id:
                raise AppError(code="FORBIDDEN", message="Cannot include another teacher's private question.", status_code=status.HTTP_403_FORBIDDEN)
            if q.status != "approved":
                raise AppError(
                    code="QUESTION_NOT_APPROVED",
                    message="Only approved Question Vault items can be added to an exam.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if q.content_hash in seen_hashes:
                continue
            seen_hashes.add(q.content_hash)
            snapshots_data.append(
                {
                    "question_id": q.id,
                    "question_version": q.version,
                    "prompt_text": q.prompt_text,
                    "question_type": q.question_type,
                    "options_json": q.options_json,
                    "expected_answer": q.expected_answer,
                    "accepted_answers_json": q.accepted_answers_json,
                    "rubric_json": q.rubric_json,
                    "topic_id": q.topic_id,
                    "concept_id": q.concept_id,
                    "difficulty": q.difficulty,
                    "max_marks": _q2(q.max_marks),
                    "verification_status": q.verification_status,
                }
            )
    else:
        # Select approved vault items first, then supplement with deterministic verified practice questions
        topics = payload.topics or ["quadratic", "linear"]
        stmt = (
            select(QuestionItem)
            .where(
                QuestionItem.owner_id == owner_id,
                QuestionItem.status == "approved",
                QuestionItem.topic_id.in_(topics),
            )
            .limit(payload.questionCount)
        )
        vault_items = list(db.scalars(stmt).all())
        for q in vault_items:
            snapshots_data.append(
                {
                    "question_id": q.id,
                    "question_version": q.version,
                    "prompt_text": q.prompt_text,
                    "question_type": q.question_type,
                    "options_json": q.options_json,
                    "expected_answer": q.expected_answer,
                    "accepted_answers_json": q.accepted_answers_json,
                    "rubric_json": q.rubric_json,
                    "topic_id": q.topic_id,
                    "concept_id": q.concept_id,
                    "difficulty": q.difficulty,
                    "max_marks": _q2(q.max_marks),
                    "verification_status": q.verification_status,
                }
            )
        remaining = payload.questionCount - len(snapshots_data)
        if remaining > 0:
            gen_topic = topics[0]
            cands = _deterministic_question_candidates(
                QuestionGenerateRequest(
                    subject=payload.subject,
                    gradeLevel=payload.gradeLevel,
                    topicId=gen_topic,
                    difficulty=payload.difficulty,
                    count=remaining,
                    questionType="equation",
                    maxMarks=2.0,
                )
            )
            for cand in cands:
                ver_s, _ = verify_question_answer(
                    question_type="equation",
                    prompt_text=cand["promptText"],
                    expected_answer=cand["expectedAnswer"],
                    options=[],
                )
                if ver_s == "rejected":
                    continue
                rubric_d = validate_rubric([RubricCriterion(**r) for r in cand.get("rubric", [])], _q2(2.0))
                snapshots_data.append(
                    {
                        "question_id": None,
                        "question_version": 1,
                        "prompt_text": cand["promptText"],
                        "question_type": "equation",
                        "options_json": "[]",
                        "expected_answer": cand["expectedAnswer"],
                        "accepted_answers_json": "[]",
                        "rubric_json": json.dumps(rubric_d, ensure_ascii=False),
                        "topic_id": gen_topic,
                        "concept_id": cand.get("conceptId") or _default_concept_for_topic(gen_topic),
                        "difficulty": payload.difficulty,
                        "max_marks": _q2(2.0),
                        "verification_status": ver_s,
                    }
                )

    if not snapshots_data:
        raise AppError(
            code="EXAM_EMPTY",
            message="No valid approved questions available to create this exam.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    total_marks = sum((s["max_marks"] for s in snapshots_data), _ZERO)
    now = _utcnow()
    # Timed mocks and published assessments never allow hints by default unless explicitly permitted
    hints_ok = bool(payload.hintsAllowed) if payload.mode == "practice" else False
    exam = ExamDefinition(
        public_id=str(uuid4()),
        owner_id=owner_id,
        class_id=class_pk,
        title=payload.title.strip(),
        subject=payload.subject,
        grade_level=payload.gradeLevel,
        topics_json=json.dumps(payload.topics or ["quadratic"], ensure_ascii=False),
        difficulty=payload.difficulty,
        mode=payload.mode,
        status="draft" if payload.mode == "published_assessment" else "ready",
        duration_minutes=payload.durationMinutes,
        total_marks=_q2(total_marks),
        hints_allowed=hints_ok,
        reveal_after_submit=bool(payload.revealAfterSubmit),
        created_at=now,
        updated_at=now,
    )
    db.add(exam)
    db.flush()

    for idx, sd in enumerate(snapshots_data, start=1):
        db.add(ExamQuestionSnapshot(exam_id=exam.id, order_index=idx, **sd))

    db.commit()
    db.refresh(exam)
    return _serialize_exam_def(exam, include_answer_keys=True, class_public_id=class_public_id)


def publish_exam_definition(db: Session, *, teacher_id: int, exam_public_id: str) -> ExamDefinitionResponse:
    exam = db.scalar(select(ExamDefinition).where(ExamDefinition.public_id == exam_public_id))
    if exam is None:
        raise AppError(code="NOT_FOUND", message="Exam not found.", status_code=status.HTTP_404_NOT_FOUND)
    if exam.owner_id != teacher_id:
        raise AppError(code="FORBIDDEN", message="Only the owning teacher can publish this exam.", status_code=status.HTTP_403_FORBIDDEN)
    exam.status = "published"
    exam.published_at = _utcnow()
    exam.updated_at = exam.published_at
    db.commit()
    db.refresh(exam)
    cls_pub = None
    if exam.class_id:
        cls = db.get(Class, exam.class_id)
        cls_pub = cls.public_id if cls else None
    return _serialize_exam_def(exam, include_answer_keys=True, class_public_id=cls_pub)


def list_accessible_exams(db: Session, *, user_id: int, role: str) -> list[ExamDefinitionResponse]:
    if role == "teacher":
        rows = list(
            db.scalars(
                select(ExamDefinition)
                .where(ExamDefinition.owner_id == user_id)
                .order_by(ExamDefinition.created_at.desc())
                .limit(50)
            ).all()
        )
        return [_serialize_exam_def(e, include_answer_keys=True) for e in rows]

    # Students see their own private exams + published assessments for classes they belong to (NO answer keys!)
    class_ids = list(
        db.scalars(select(Membership.class_id).where(Membership.student_id == user_id)).all()
    )
    rows = list(
        db.scalars(
            select(ExamDefinition)
            .where(
                (ExamDefinition.owner_id == user_id)
                | (
                    (ExamDefinition.status == "published")
                    & (ExamDefinition.class_id.in_(class_ids) if class_ids else False)
                )
            )
            .order_by(ExamDefinition.created_at.desc())
            .limit(50)
        ).all()
    )
    return [_serialize_exam_def(e, include_answer_keys=False) for e in rows]


def _serialize_session(db: Session, sess: ExamSession, exam: ExamDefinition) -> ExamSessionResponse:
    now = _utcnow()
    exp = _as_utc(sess.expires_at) or now
    started = _as_utc(sess.started_at) or now
    remaining = max(0, int((exp - now).total_seconds())) if sess.status == "in_progress" else 0
    reveal_keys = sess.status in ("evaluated", "requires_review", "submitted", "expired") and bool(exam.reveal_after_submit)
    answer_locked = not reveal_keys

    snaps = sorted(exam.questions, key=lambda q: q.order_index)
    resp_by_snap = {r.snapshot_id: r for r in sess.responses}

    return ExamSessionResponse(
        id=sess.public_id,
        examId=exam.public_id,
        examTitle=exam.title,
        mode=exam.mode,
        status=sess.status,
        attemptNumber=sess.attempt_number,
        startedAt=started,
        expiresAt=exp,
        serverNow=now,
        remainingSeconds=remaining,
        submittedAt=sess.submitted_at,
        totalScore=_decimal_to_float(sess.total_score),
        maxScore=_decimal_to_float(sess.max_score) or 0.0,
        requiresManualReview=bool(sess.requires_manual_review),
        hintsAllowed=bool(exam.hints_allowed),
        answerLocked=answer_locked,
        questions=[
            ExamQuestionPublic(
                snapshotId=s.id,
                orderIndex=s.order_index,
                promptText=s.prompt_text,
                questionType=s.question_type,
                options=json.loads(s.options_json or "[]"),
                topicId=s.topic_id,
                conceptId=s.concept_id,
                difficulty=s.difficulty,
                maxMarks=_decimal_to_float(s.max_marks) or 0.0,
                verificationStatus=s.verification_status,
                expectedAnswer=s.expected_answer if reveal_keys else None,
                rubric=[RubricCriterion(**r) for r in json.loads(s.rubric_json or "[]")] if reveal_keys else [],
            )
            for s in snaps
        ],
        responses=[
            ExamResponseView(
                id=resp_by_snap[s.id].id,
                snapshotId=s.id,
                orderIndex=s.order_index,
                promptText=s.prompt_text,
                questionType=s.question_type,
                answerText=resp_by_snap[s.id].answer_text,
                workingLines=json.loads(resp_by_snap[s.id].working_lines_json or "[]"),
                version=resp_by_snap[s.id].version,
                suggestedScore=_decimal_to_float(resp_by_snap[s.id].suggested_score) if reveal_keys else None,
                approvedScore=_decimal_to_float(resp_by_snap[s.id].approved_score) if reveal_keys else None,
                maxScore=_decimal_to_float(s.max_marks) or 0.0,
                status=resp_by_snap[s.id].status,
                criterionMarks=(
                    [CriterionMark(**m) for m in json.loads(resp_by_snap[s.id].criterion_marks_json or "[]")]
                    if reveal_keys
                    else []
                ),
                feedbackText=resp_by_snap[s.id].feedback_text if reveal_keys else "",
                provenance=resp_by_snap[s.id].provenance,
                expectedAnswer=s.expected_answer if reveal_keys else None,
            )
            for s in snaps
            if s.id in resp_by_snap
        ],
        evaluationSummary=json.loads(sess.evaluation_summary_json or "{}") if reveal_keys else {},
    )


def start_or_resume_exam_session(db: Session, *, user_id: int, exam_public_id: str) -> ExamSessionResponse:
    """Start a server-timed session (or resume existing active session — refresh NEVER resets expires_at!)."""
    exam = db.scalar(select(ExamDefinition).where(ExamDefinition.public_id == exam_public_id))
    if exam is None:
        raise AppError(code="NOT_FOUND", message="Exam not found.", status_code=status.HTTP_404_NOT_FOUND)

    # Authorization: owner OR enrolled student of published class assessment
    is_authorized = exam.owner_id == user_id
    if not is_authorized and exam.status == "published" and exam.class_id is not None:
        member = db.scalar(
            select(Membership.id).where(Membership.class_id == exam.class_id, Membership.student_id == user_id)
        )
        is_authorized = member is not None
    if not is_authorized:
        raise AppError(code="FORBIDDEN", message="You are not authorized to take this exam.", status_code=status.HTTP_403_FORBIDDEN)

    existing_active = db.scalar(
        select(ExamSession)
        .where(
            ExamSession.exam_id == exam.id,
            ExamSession.user_id == user_id,
            ExamSession.status == "in_progress",
        )
        .order_by(ExamSession.attempt_number.desc())
    )
    if existing_active is not None:
        # Auto-expire if server clock has passed expires_at
        if (_as_utc(existing_active.expires_at) or _utcnow()) <= _utcnow():
            return _finalize_submission(db, existing_active, exam, submit_request_id=None, expired=True)
        return _serialize_session(db, existing_active, exam)

    max_attempt = int(
        db.scalar(
            select(func.coalesce(func.max(ExamSession.attempt_number), 0)).where(
                ExamSession.exam_id == exam.id, ExamSession.user_id == user_id
            )
        )
        or 0
    )
    if exam.mode == "published_assessment" and max_attempt >= 1:
        raise AppError(
            code="EXAM_ALREADY_SUBMITTED",
            message="You have already submitted this published assessment.",
            status_code=status.HTTP_409_CONFLICT,
        )

    now = _utcnow()
    sess = ExamSession(
        public_id=str(uuid4()),
        exam_id=exam.id,
        user_id=user_id,
        attempt_number=max_attempt + 1,
        status="in_progress",
        started_at=now,
        expires_at=now + timedelta(minutes=exam.duration_minutes),
        max_score=_q2(exam.total_marks),
    )
    db.add(sess)
    db.flush()

    for snap in sorted(exam.questions, key=lambda q: q.order_index):
        db.add(
            ExamResponse(
                session_id=sess.id,
                snapshot_id=snap.id,
                answer_text="",
                working_lines_json="[]",
                version=1,
                max_score=_q2(snap.max_marks),
                status="draft",
                updated_at=now,
            )
        )
    db.commit()
    db.refresh(sess)
    return _serialize_session(db, sess, exam)


def save_exam_response(
    db: Session,
    *,
    user_id: int,
    session_public_id: str,
    payload: ExamResponseSaveRequest,
) -> ExamSessionResponse:
    sess = db.scalar(select(ExamSession).where(ExamSession.public_id == session_public_id))
    if sess is None:
        raise AppError(code="NOT_FOUND", message="Exam session not found.", status_code=status.HTTP_404_NOT_FOUND)
    if sess.user_id != user_id:
        raise AppError(code="FORBIDDEN", message="You do not own this exam session.", status_code=status.HTTP_403_FORBIDDEN)
    exam = db.get(ExamDefinition, sess.exam_id)
    assert exam is not None
    if sess.status != "in_progress":
        raise AppError(
            code="EXAM_LOCKED_IMMUTABLE",
            message="Submitted or expired exam answers cannot be modified.",
            status_code=status.HTTP_409_CONFLICT,
        )
    if (_as_utc(sess.expires_at) or _utcnow()) <= _utcnow():
        _finalize_submission(db, sess, exam, submit_request_id=None, expired=True)
        raise AppError(
            code="EXAM_EXPIRED",
            message="Exam time has expired; your saved answers were submitted automatically.",
            status_code=status.HTTP_409_CONFLICT,
        )

    resp = db.scalar(
        select(ExamResponse).where(
            ExamResponse.session_id == sess.id,
            ExamResponse.snapshot_id == payload.snapshotId,
        )
    )
    if resp is None:
        raise AppError(code="NOT_FOUND", message="Exam question not found in this session.", status_code=status.HTTP_404_NOT_FOUND)
    resp.answer_text = payload.answerText
    resp.working_lines_json = json.dumps(payload.workingLines, ensure_ascii=False)
    resp.version += 1
    resp.updated_at = _utcnow()
    db.commit()
    db.refresh(sess)
    return _serialize_session(db, sess, exam)


def _finalize_submission(
    db: Session,
    sess: ExamSession,
    exam: ExamDefinition,
    *,
    submit_request_id: str | None,
    expired: bool = False,
) -> ExamSessionResponse:
    now = _utcnow()
    if sess.status != "in_progress":
        return _serialize_session(db, sess, exam)

    # Atomic guard against concurrent double submit
    if submit_request_id:
        sess.submit_request_id = submit_request_id

    snaps = {s.id: s for s in exam.questions}
    total_score = _ZERO
    any_review = False
    verified_full = 0
    for resp in sess.responses:
        snap = snaps.get(resp.snapshot_id)
        if snap is None:
            continue
        sc, st, cmarks, fb, prov = evaluate_response_with_rubric(
            prompt_text=snap.prompt_text,
            question_type=snap.question_type,
            expected_answer=snap.expected_answer,
            accepted_answers=json.loads(snap.accepted_answers_json or "[]"),
            rubric_raw=json.loads(snap.rubric_json or "[]"),
            max_marks=_q2(snap.max_marks),
            answer_text=resp.answer_text,
            working_lines=json.loads(resp.working_lines_json or "[]"),
        )
        resp.suggested_score = sc
        resp.approved_score = sc if st != "requires_review" else None
        resp.status = st
        resp.criterion_marks_json = json.dumps([m.model_dump() for m in cmarks], ensure_ascii=False)
        resp.feedback_text = fb
        resp.provenance = prov
        resp.updated_at = now
        if sc is None or st == "requires_review":
            any_review = True
        else:
            total_score += sc
            if sc == _q2(snap.max_marks):
                verified_full += 1

        # Record independent verified evidence in shared Learning DNA!
        is_verified = st == "evaluated" and snap.question_type != "conceptual"
        try:
            record_learning_event(
                db,
                user_id=sess.user_id,
                attempt_public_id=f"exam-{sess.public_id}-q{snap.order_index}",
                request_id=f"exam-submit-{sess.public_id}-{snap.id}",
                context_mode="assignment" if exam.mode == "published_assessment" else "private",
                event_type="attempt_submit",
                problem_text=snap.prompt_text,
                lines=json.loads(resp.working_lines_json or "[]"),
                outcome="complete_and_correct" if (sc is not None and sc == _q2(snap.max_marks)) else "first_incorrect_line",
                is_verified=is_verified,
                first_wrong_line=None,
                mistake_category=None if (sc is not None and sc == _q2(snap.max_marks)) else "EXAM_PARTIAL_OR_INCORRECT",
                hint_used=False,
                hint_level=0,
                is_completed=(sc is not None and sc == _q2(snap.max_marks)),
                provenance=prov,
                metadata={"assessmentKind": "exam_independent", "examMode": exam.mode, "examId": exam.public_id},
            )
        except Exception:
            pass

    sess.total_score = total_score
    sess.requires_manual_review = any_review
    sess.submitted_at = now
    sess.status = "requires_review" if any_review else ("expired" if expired else "evaluated")
    sess.evaluation_summary_json = json.dumps(
        {
            "questionCount": len(snaps),
            "verifiedFullMarksCount": verified_full,
            "requiresManualReview": any_review,
            "expiredAutoSubmit": expired,
            "mode": exam.mode,
        },
        ensure_ascii=False,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        refreshed = db.scalar(select(ExamSession).where(ExamSession.public_id == sess.public_id))
        assert refreshed is not None
        return _serialize_session(db, refreshed, exam)
    db.refresh(sess)
    return _serialize_session(db, sess, exam)


def submit_exam_session(
    db: Session,
    *,
    user_id: int,
    session_public_id: str,
    submit_request_id: str,
) -> ExamSessionResponse:
    sess = db.scalar(select(ExamSession).where(ExamSession.public_id == session_public_id))
    if sess is None:
        raise AppError(code="NOT_FOUND", message="Exam session not found.", status_code=status.HTTP_404_NOT_FOUND)
    if sess.user_id != user_id:
        raise AppError(code="FORBIDDEN", message="You do not own this exam session.", status_code=status.HTTP_403_FORBIDDEN)
    exam = db.get(ExamDefinition, sess.exam_id)
    assert exam is not None

    # Idempotent retry with same submit_request_id returns exact committed result
    if sess.status != "in_progress":
        if sess.submit_request_id == submit_request_id:
            return _serialize_session(db, sess, exam)
        raise AppError(
            code="EXAM_ALREADY_SUBMITTED",
            message="This exam session has already been submitted.",
            status_code=status.HTTP_409_CONFLICT,
        )
    expired = (_as_utc(sess.expires_at) or _utcnow()) <= _utcnow()
    return _finalize_submission(db, sess, exam, submit_request_id=submit_request_id, expired=expired)
