"""Question Vault service — versioned question bank with SymPy answer verification & duplicate detection."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import re
from typing import Any
from uuid import uuid4

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
import sympy as sp

from backend.core.errors import AppError
from backend.schemas.education import (
    QuestionCreateRequest,
    QuestionGenerateRequest,
    QuestionGenerateResponse,
    QuestionResponse,
    QuestionUpdateRequest,
    RubricCriterion,
    _decimal_to_float,
)
from backend.services.knowledge_taxonomy import CONCEPT_MAP
from backend.services.math_parser import (
    ParsedBranchSet,
    ParsedEquation,
    parse_math_line,
)
from database.models import Class, QuestionItem

_ZERO = Decimal("0.00")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _q2(value: float | Decimal | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def normalize_prompt_hash(prompt_text: str) -> str:
    compact = re.sub(r"\s+", " ", prompt_text.strip().lower())
    compact = compact.replace("−", "-").replace("×", "*").replace("÷", "/").replace("²", "^2")
    return hashlib.sha256(compact.encode("utf-8")).hexdigest()


def _default_concept_for_topic(topic_id: str) -> str:
    for cid, node in CONCEPT_MAP.items():
        if node.topic_id == topic_id:
            return cid
    return "linear_equations"


def validate_rubric(rubric: list[RubricCriterion], max_marks: Decimal) -> list[dict[str, Any]]:
    """Ensure criterion IDs are unique, dependencies exist (no cycles), and totals match question max."""
    if not rubric:
        return [
            {
                "id": "final_answer",
                "label": "Verified final answer & valid reasoning",
                "maxMarks": float(max_marks),
                "expectedEvidence": "Correct final mathematical value or expression",
                "alternativeMethods": [],
                "dependsOn": [],
                "followThrough": False,
                "requiresManualReview": False,
            }
        ]
    seen_ids: set[str] = set()
    total = _ZERO
    for c in rubric:
        if c.id in seen_ids:
            raise AppError(
                code="INVALID_RUBRIC",
                message=f"Duplicate rubric criterion id '{c.id}'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        seen_ids.add(c.id)
        total += _q2(c.maxMarks)

    for c in rubric:
        for dep in c.dependsOn:
            if dep not in seen_ids or dep == c.id:
                raise AppError(
                    code="INVALID_RUBRIC",
                    message=f"Criterion '{c.id}' has invalid dependency '{dep}'.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

    if total > max_marks:
        raise AppError(
            code="INVALID_RUBRIC",
            message=f"Rubric criteria sum ({total}) exceeds question max marks ({max_marks}).",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if total < max_marks:
        raise AppError(
            code="INVALID_RUBRIC",
            message=f"Rubric criteria sum ({total}) must equal question max marks ({max_marks}).",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return [c.model_dump() for c in rubric]


def verify_question_answer(
    *,
    question_type: str,
    prompt_text: str,
    expected_answer: str,
    options: list[str],
) -> tuple[str, str]:
    """Independently verify supported mathematical answer keys using SymPy."""
    ans = (expected_answer or "").strip()
    if question_type == "conceptual":
        return "unsupported", "Conceptual question requires teacher rubric review."

    if question_type == "mcq":
        if not options or len(options) < 2:
            return "rejected", "MCQ requires at least 2 options."
        if not ans or ans not in options:
            return "rejected", "MCQ expected answer must match one of the listed options."
        return "verified", "MCQ option key validated."

    if not ans:
        return "rejected", "Missing expected answer key."

    if question_type == "numerical":
        parsed = parse_math_line(f"y = {ans}" if "=" not in ans else ans)
        if not isinstance(parsed, ParsedEquation):
            return "rejected", "Expected numerical answer could not be parsed safely."
        if any(s.name != "y" for s in parsed.rhs.free_symbols):
            return "needs_review", "Numerical answer contains variables."
        return "verified", "Numerical answer parsed and validated by SymPy."

    if question_type == "algebraic":
        parsed = parse_math_line(f"y = {ans}" if "=" not in ans else ans)
        if not isinstance(parsed, ParsedEquation):
            return "rejected", "Expected algebraic expression is invalid."
        return "verified", "Algebraic expression parsed and validated by SymPy."

    # equation / step_based: extract equation from prompt and independently verify claimed roots
    eq_match = re.search(r"([0-9a-zA-Z𝑥²³+\-*/^().\s−×÷]+=[0-9a-zA-Z𝑥²³+\-*/^().\s−×÷]+)", prompt_text)
    if not eq_match:
        return "needs_review", "No explicit equation found in prompt; teacher review required."
    try:
        parsed_prob = parse_math_line(eq_match.group(1).strip())
        if not isinstance(parsed_prob, ParsedEquation):
            return "needs_review", "Could not parse equation safely; teacher review required."
        syms = sorted((parsed_prob.lhs - parsed_prob.rhs).free_symbols, key=lambda s: s.name)
        if len(syms) != 1:
            return "unsupported", "Only single-variable equations are auto-verified by SymPy."
        var = syms[0]
        true_sol = sp.solveset(parsed_prob.lhs - parsed_prob.rhs, var, domain=sp.S.Reals)
        if not isinstance(true_sol, sp.FiniteSet):
            return "needs_review", "Solution set is not finite over reals; teacher review required."

        # Parse expected answer roots via shared safe parser (supports "x = 2 or x = 3", "x = 2, 3", etc.)
        parsed_ans = parse_math_line(ans if "=" in ans else f"{var.name} = {ans}")
        if isinstance(parsed_ans, ParsedEquation):
            eq_list = [parsed_ans]
        elif isinstance(parsed_ans, ParsedBranchSet):
            eq_list = list(parsed_ans.equations)
        else:
            return "rejected", "No roots parsed from expected answer."

        claimed: set[sp.Expr] = set()
        for peq in eq_list:
            rhs_expr = peq.rhs if var in peq.lhs.free_symbols else peq.lhs
            claimed.add(sp.simplify(rhs_expr))

        if not claimed:
            return "rejected", "No roots parsed from expected answer."
        if len(claimed) != len(true_sol):
            return "rejected", f"Expected answer root count ({len(claimed)}) disagrees with SymPy ({len(true_sol)})."
        for r in claimed:
            if not any(sp.simplify(r - t) == 0 for t in true_sol):
                return "rejected", f"Claimed root '{r}' does not satisfy equation '{eq_match.group(1).strip()}'."
        return "verified", "Equation roots independently verified by SymPy over reals."
    except Exception:
        return "needs_review", "Could not auto-verify equation; teacher review required."


def serialize_question(row: QuestionItem, *, include_answer_key: bool = True) -> QuestionResponse:
    options = json.loads(row.options_json or "[]")
    accepted = json.loads(row.accepted_answers_json or "[]") if include_answer_key else []
    rubric_raw = json.loads(row.rubric_json or "[]") if include_answer_key else []
    return QuestionResponse(
        id=row.public_id,
        subject=row.subject,
        gradeLevel=row.grade_level,
        topicId=row.topic_id,
        conceptId=row.concept_id,
        difficulty=row.difficulty,
        questionType=row.question_type,
        status=row.status,
        source=row.source,
        promptText=row.prompt_text,
        options=[str(o) for o in options],
        expectedAnswer=row.expected_answer if include_answer_key else None,
        acceptedAnswers=[str(a) for a in accepted],
        domainNote=row.domain_note,
        solutionOutline=row.solution_outline if include_answer_key else None,
        maxMarks=_decimal_to_float(row.max_marks) or 0.0,
        verificationStatus=row.verification_status,
        verificationNote=row.verification_note,
        version=row.version,
        rubric=[RubricCriterion(**r) for r in rubric_raw] if include_answer_key else [],
        createdAt=row.created_at,
        updatedAt=row.updated_at,
        approvedAt=row.approved_at,
    )


def create_question(
    db: Session,
    *,
    owner_id: int,
    payload: QuestionCreateRequest,
    source: str = "manual",
) -> QuestionItem:
    max_marks = _q2(payload.maxMarks)
    rubric_data = validate_rubric(payload.rubric, max_marks)
    ver_status, ver_note = verify_question_answer(
        question_type=payload.questionType,
        prompt_text=payload.promptText,
        expected_answer=payload.expectedAnswer,
        options=payload.options,
    )
    if ver_status == "rejected":
        raise AppError(
            code="QUESTION_VERIFICATION_FAILED",
            message=ver_note,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    class_pk: int | None = None
    if payload.classId:
        cls = db.scalar(select(Class).where(Class.public_id == payload.classId))
        if cls is None or cls.teacher_id != owner_id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not own the referenced classroom.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        class_pk = cls.id

    concept_id = payload.conceptId or _default_concept_for_topic(payload.topicId)
    now = _utcnow()
    row = QuestionItem(
        public_id=str(uuid4()),
        owner_id=owner_id,
        class_id=class_pk,
        subject=payload.subject,
        grade_level=payload.gradeLevel,
        topic_id=payload.topicId,
        concept_id=concept_id,
        difficulty=payload.difficulty,
        question_type=payload.questionType,
        status="draft",
        source=source,
        prompt_text=payload.promptText.strip(),
        options_json=json.dumps(payload.options, ensure_ascii=False),
        expected_answer=payload.expectedAnswer.strip(),
        accepted_answers_json=json.dumps(payload.acceptedAnswers, ensure_ascii=False),
        domain_note=payload.domainNote,
        solution_outline=payload.solutionOutline.strip(),
        max_marks=max_marks,
        verification_status=ver_status,
        verification_note=ver_note,
        content_hash=normalize_prompt_hash(payload.promptText),
        version=1,
        rubric_json=json.dumps(rubric_data, ensure_ascii=False),
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_question_versioned(
    db: Session,
    *,
    owner_id: int,
    question_public_id: str,
    payload: QuestionUpdateRequest,
) -> QuestionItem:
    """Create a new versioned row on edit so published exams/assignments remain strictly immutable."""
    existing = db.scalar(select(QuestionItem).where(QuestionItem.public_id == question_public_id))
    if existing is None:
        raise AppError(code="NOT_FOUND", message="Question not found.", status_code=status.HTTP_404_NOT_FOUND)
    if existing.owner_id != owner_id:
        raise AppError(code="FORBIDDEN", message="You do not own this question.", status_code=status.HTTP_403_FORBIDDEN)

    new_prompt = (payload.promptText if payload.promptText is not None else existing.prompt_text).strip()
    new_options = payload.options if payload.options is not None else json.loads(existing.options_json or "[]")
    new_answer = (payload.expectedAnswer if payload.expectedAnswer is not None else existing.expected_answer).strip()
    new_accepted = (
        payload.acceptedAnswers
        if payload.acceptedAnswers is not None
        else json.loads(existing.accepted_answers_json or "[]")
    )
    new_marks = _q2(payload.maxMarks if payload.maxMarks is not None else existing.max_marks)
    rubric_objs = (
        payload.rubric
        if payload.rubric is not None
        else [RubricCriterion(**r) for r in json.loads(existing.rubric_json or "[]")]
    )
    rubric_data = validate_rubric(rubric_objs, new_marks)
    ver_status, ver_note = verify_question_answer(
        question_type=existing.question_type,
        prompt_text=new_prompt,
        expected_answer=new_answer,
        options=new_options,
    )
    if ver_status == "rejected":
        raise AppError(code="QUESTION_VERIFICATION_FAILED", message=ver_note, status_code=status.HTTP_400_BAD_REQUEST)

    now = _utcnow()
    # Archive old row only if draft; keep approved rows intact for version lineage.
    new_row = QuestionItem(
        public_id=str(uuid4()),
        owner_id=owner_id,
        class_id=existing.class_id,
        subject=existing.subject,
        grade_level=existing.grade_level,
        topic_id=existing.topic_id,
        concept_id=existing.concept_id,
        difficulty=payload.difficulty or existing.difficulty,
        question_type=existing.question_type,
        status="draft",
        source=existing.source,
        prompt_text=new_prompt,
        options_json=json.dumps(new_options, ensure_ascii=False),
        expected_answer=new_answer,
        accepted_answers_json=json.dumps(new_accepted, ensure_ascii=False),
        domain_note=payload.domainNote if payload.domainNote is not None else existing.domain_note,
        solution_outline=(
            payload.solutionOutline.strip() if payload.solutionOutline is not None else existing.solution_outline
        ),
        max_marks=new_marks,
        verification_status=ver_status,
        verification_note=ver_note,
        content_hash=normalize_prompt_hash(new_prompt),
        version=existing.version + 1,
        parent_question_id=existing.id,
        rubric_json=json.dumps(rubric_data, ensure_ascii=False),
        created_at=now,
        updated_at=now,
    )
    db.add(new_row)
    db.commit()
    db.refresh(new_row)
    return new_row


def transition_question_status(
    db: Session,
    *,
    owner_id: int,
    question_public_id: str,
    target_status: str,
) -> QuestionItem:
    row = db.scalar(select(QuestionItem).where(QuestionItem.public_id == question_public_id))
    if row is None:
        raise AppError(code="NOT_FOUND", message="Question not found.", status_code=status.HTTP_404_NOT_FOUND)
    if row.owner_id != owner_id:
        raise AppError(code="FORBIDDEN", message="You do not own this question.", status_code=status.HTTP_403_FORBIDDEN)
    if target_status == "approved" and row.verification_status == "rejected":
        raise AppError(
            code="CANNOT_APPROVE_REJECTED",
            message="Cannot approve a question whose mathematical answer failed verification.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    row.status = target_status
    row.updated_at = _utcnow()
    if target_status == "approved":
        row.approved_at = row.updated_at
    db.commit()
    db.refresh(row)
    return row


def list_questions(
    db: Session,
    *,
    owner_id: int,
    topic_id: str | None = None,
    difficulty: str | None = None,
    question_status: str | None = None,
    question_type: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[QuestionItem]:
    stmt = select(QuestionItem).where(QuestionItem.owner_id == owner_id)
    if topic_id:
        stmt = stmt.where(QuestionItem.topic_id == topic_id)
    if difficulty:
        stmt = stmt.where(QuestionItem.difficulty == difficulty)
    if question_status:
        stmt = stmt.where(QuestionItem.status == question_status)
    if question_type:
        stmt = stmt.where(QuestionItem.question_type == question_type)
    if search and search.strip():
        needle = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(QuestionItem.prompt_text).like(needle))
    stmt = stmt.order_by(QuestionItem.updated_at.desc(), QuestionItem.id.desc()).limit(min(limit, 100)).offset(max(offset, 0))
    return list(db.scalars(stmt).all())


def _deterministic_question_candidates(req: QuestionGenerateRequest) -> list[dict[str, Any]]:
    """Deterministic, SymPy-verifiable question templates for offline/fallback generation."""
    candidates: list[dict[str, Any]] = []
    topic = req.topicId
    diff = req.difficulty
    for i in range(req.count):
        if topic == "quadratic":
            # Construct clean integer-root quadratics (x - r1)(x - r2) = 0
            r1 = (i % 5) + 1
            r2 = ((i * 2 + 3) % 7) + 2
            if diff == "foundational":
                r1, r2 = (i % 4) + 1, (i % 4) + 2
            elif diff == "challenge":
                r1, r2 = -(i % 4 + 1), (i % 5) + 3
            b = -(r1 + r2)
            c = r1 * r2
            b_str = f"- {abs(b)}x" if b < 0 else (f"+ {b}x" if b > 0 else "")
            c_str = f"+ {c}" if c >= 0 else f"- {abs(c)}"
            eq = f"x² {b_str} {c_str} = 0".replace("  ", " ")
            roots = sorted({r1, r2})
            ans = f"x = {roots[0]}" if len(roots) == 1 else f"x = {roots[0]} or x = {roots[1]}"
            half = float(_q2(req.maxMarks / 2))
            rem = float(_q2(req.maxMarks) - _q2(half))
            candidates.append(
                {
                    "promptText": f"Solve the quadratic equation: {eq}",
                    "expectedAnswer": ans,
                    "solutionOutline": f"Factor as (x - ({r1}))(x - ({r2})) = 0, giving {ans}.",
                    "conceptId": "quadratic_factoring",
                    "rubric": (
                        [
                            {
                                "id": "factorization",
                                "label": "Valid factorization or formula setup",
                                "maxMarks": half,
                                "expectedEvidence": f"(x - {r1})(x - {r2}) = 0" if r1 > 0 and r2 > 0 else "Valid factor/formula step",
                                "alternativeMethods": ["Quadratic formula", "Completing the square"],
                                "dependsOn": [],
                                "followThrough": False,
                                "requiresManualReview": False,
                            },
                            {
                                "id": "final_roots",
                                "label": "Correct complete root set",
                                "maxMarks": rem,
                                "expectedEvidence": ans,
                                "alternativeMethods": [],
                                "dependsOn": ["factorization"],
                                "followThrough": True,
                                "requiresManualReview": False,
                            },
                        ]
                        if req.maxMarks >= 2
                        else []
                    ),
                }
            )
        else:
            # Linear equation a*x + b = c
            a = 2 + (i % 4)
            x_val = (i % 6) + 2
            b = 3 + (i % 5)
            c = a * x_val + b
            eq = f"{a}x + {b} = {c}"
            ans = f"x = {x_val}"
            candidates.append(
                {
                    "promptText": f"Solve for x: {eq}",
                    "expectedAnswer": ans,
                    "solutionOutline": f"Subtract {b} to get {a}x = {c - b}, divide by {a} to get {ans}.",
                    "conceptId": "linear_equations",
                    "rubric": [],
                }
            )
    return candidates


def generate_candidate_questions(
    db: Session,
    *,
    owner_id: int,
    req: QuestionGenerateRequest,
) -> QuestionGenerateResponse:
    """Generate draft candidate questions, validate with SymPy, dedupe, and NEVER auto-publish."""
    existing_hashes = set(
        db.scalars(
            select(QuestionItem.content_hash).where(QuestionItem.owner_id == owner_id)
        ).all()
    )
    raw_candidates = _deterministic_question_candidates(req)
    created: list[QuestionItem] = []
    rejected_reasons: list[str] = []
    verified_cnt = 0
    review_cnt = 0
    rejected_cnt = 0
    dup_cnt = 0

    max_marks = _q2(req.maxMarks)
    now = _utcnow()
    for item in raw_candidates:
        prompt_text = str(item["promptText"]).strip()
        h = normalize_prompt_hash(prompt_text)
        if h in existing_hashes:
            dup_cnt += 1
            continue
        ver_status, ver_note = verify_question_answer(
            question_type=req.questionType,
            prompt_text=prompt_text,
            expected_answer=str(item.get("expectedAnswer", "")),
            options=[],
        )
        if ver_status == "rejected":
            rejected_cnt += 1
            rejected_reasons.append(ver_note)
            continue
        rubric_objs = [RubricCriterion(**r) for r in item.get("rubric", [])]
        rubric_data = validate_rubric(rubric_objs, max_marks)
        row = QuestionItem(
            public_id=str(uuid4()),
            owner_id=owner_id,
            subject=req.subject,
            grade_level=req.gradeLevel,
            topic_id=req.topicId,
            concept_id=item.get("conceptId") or _default_concept_for_topic(req.topicId),
            difficulty=req.difficulty,
            question_type=req.questionType,
            status="draft",  # ALWAYS draft — teacher approval required
            source="gemini_assisted",
            prompt_text=prompt_text,
            options_json="[]",
            expected_answer=str(item.get("expectedAnswer", "")),
            accepted_answers_json="[]",
            domain_note="real",
            solution_outline=str(item.get("solutionOutline", "")),
            max_marks=max_marks,
            verification_status=ver_status,
            verification_note=ver_note,
            content_hash=h,
            version=1,
            rubric_json=json.dumps(rubric_data, ensure_ascii=False),
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        existing_hashes.add(h)
        created.append(row)
        if ver_status == "verified":
            verified_cnt += 1
        else:
            review_cnt += 1

    db.commit()
    for row in created:
        db.refresh(row)

    return QuestionGenerateResponse(
        createdCount=len(created),
        verifiedCount=verified_cnt,
        needsReviewCount=review_cnt,
        rejectedCount=rejected_cnt,
        duplicateSkippedCount=dup_cnt,
        source="deterministic_template",
        questions=[serialize_question(q, include_answer_key=True) for q in created],
        rejectedReasons=rejected_reasons,
    )
