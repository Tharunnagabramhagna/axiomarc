"""Smart Marking — exact Decimal rubric-based step marking powered by SymPy verification."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import re
from typing import Any

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session
import sympy as sp

from backend.core.errors import AppError
from backend.schemas.education import CriterionMark, MarkingAdjustmentRequest
from backend.services.math_parser import (
    ParsedBranchSet,
    ParsedEquation,
    parse_math_line,
)
from backend.services.math_verifier import verify_steps
from database.models import ExamDefinition, ExamQuestionSnapshot, ExamResponse, ExamSession, MarkingAdjustment

_ZERO = Decimal("0.00")


def _q2(value: float | Decimal | int | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _extract_root_set(text: str) -> set[sp.Expr] | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    parsed = parse_math_line(cleaned if "=" in cleaned else f"x = {cleaned}")
    if isinstance(parsed, ParsedEquation):
        eq_list = [parsed]
    elif isinstance(parsed, ParsedBranchSet):
        eq_list = list(parsed.equations)
    else:
        return None
    roots: set[sp.Expr] = set()
    for eq in eq_list:
        # Take the constant/expression side
        if eq.lhs.free_symbols and not eq.rhs.free_symbols:
            roots.add(sp.simplify(eq.rhs))
        elif eq.rhs.free_symbols and not eq.lhs.free_symbols:
            roots.add(sp.simplify(eq.lhs))
        else:
            roots.add(sp.simplify(eq.rhs))
    return roots or None


def _answers_equivalent(student_ans: str, expected_ans: str, accepted_list: list[str], qtype: str) -> bool | None:
    """Return True if equivalent, False if definitely incorrect, None if uncertain/manual review."""
    s = (student_ans or "").strip()
    if not s:
        return False
    if qtype == "conceptual":
        return None
    if qtype == "mcq":
        return s.lower() == expected_ans.strip().lower() or any(
            s.lower() == a.strip().lower() for a in accepted_list
        )
    candidates = [expected_ans, *accepted_list]
    if qtype in ("equation", "step_based"):
        s_roots = _extract_root_set(s)
        if s_roots is None:
            return None
        for cand in candidates:
            e_roots = _extract_root_set(cand)
            if e_roots is None:
                continue
            if len(s_roots) == len(e_roots) and all(
                any(sp.simplify(sr - er) == 0 for er in e_roots) for sr in s_roots
            ):
                return True
        return False
    try:
        ps = parse_math_line(f"y = {s}" if "=" not in s else s)
        if not isinstance(ps, ParsedEquation):
            return None
        s_expr = ps.rhs
        for cand in candidates:
            if not cand.strip():
                continue
            pe = parse_math_line(f"y = {cand}" if "=" not in cand else cand)
            if not isinstance(pe, ParsedEquation):
                continue
            e_expr = pe.rhs
            if sp.simplify(s_expr - e_expr) == 0:
                return True
        return False
    except Exception:
        return None


def evaluate_response_with_rubric(
    *,
    prompt_text: str,
    question_type: str,
    expected_answer: str,
    accepted_answers: list[str],
    rubric_raw: list[dict[str, Any]],
    max_marks: Decimal,
    answer_text: str,
    working_lines: list[str],
) -> tuple[Decimal | None, str, list[CriterionMark], str, str]:
    """Evaluate one student response deterministically using SymPy + exact Decimal rubric rules.

    Returns: (suggested_score, status, criterion_marks, feedback_text, provenance)
    - Never returns negative marks.
    - Never exceeds criterion max or question max.
    - Never awards duplicate credit for the same criterion ID.
    - Never treats uncertainty/conceptual prompts as zero marks — returns 'requires_review'.
    """
    max_m = _q2(max_marks)
    if not rubric_raw:
        rubric_raw = [
            {
                "id": "final_answer",
                "label": "Verified final answer & reasoning",
                "maxMarks": float(max_m),
                "expectedEvidence": expected_answer,
                "alternativeMethods": [],
                "dependsOn": [],
                "followThrough": False,
                "requiresManualReview": question_type == "conceptual",
            }
        ]

    clean_lines = [ln.strip() for ln in working_lines if ln and ln.strip()]
    final_ans = (answer_text or "").strip() or (clean_lines[-1] if clean_lines else "")

    # Conceptual or explicitly manual-review question: never auto-zero!
    if question_type == "conceptual" or any(r.get("requiresManualReview") for r in rubric_raw):
        marks = [
            CriterionMark(
                criterionId=str(r["id"]),
                label=str(r.get("label", r["id"])),
                awardedMarks=0.0,
                maxMarks=float(_q2(r["maxMarks"])),
                status="requires_review",
                evidence=final_ans or "Submitted response",
                reason="Requires teacher rubric review — not auto-marked as zero.",
            )
            for r in rubric_raw
        ]
        return (
            None,
            "requires_review",
            marks,
            "Submitted for teacher review (manual rubric required).",
            "needs_clarification",
        )

    # Blank answer gets 0 cleanly for deterministic auto-gradable items
    if not final_ans and not clean_lines:
        marks = [
            CriterionMark(
                criterionId=str(r["id"]),
                label=str(r.get("label", r["id"])),
                awardedMarks=0.0,
                maxMarks=float(_q2(r["maxMarks"])),
                status="not_awarded",
                evidence="",
                reason="No answer or working submitted.",
            )
            for r in rubric_raw
        ]
        return (
            _ZERO,
            "evaluated",
            marks,
            "No answer was submitted.",
            "incorrect_step",
        )

    # Extract equation if step-based/equation question
    eq_match = re.search(r"([0-9a-zA-Z𝑥²³+\-*/^().\s−×÷]+=[0-9a-zA-Z𝑥²³+\-*/^().\s−×÷]+)", prompt_text)
    problem_eq = eq_match.group(1).strip() if eq_match else ""

    eq_check = _answers_equivalent(final_ans, expected_answer, accepted_answers, question_type)

    # Check intermediate steps via SymPy (accepts alternative valid methods!)
    step_verified_prefix = 0
    step_has_error = False
    step_unverified = False
    if clean_lines and problem_eq and question_type in ("equation", "step_based"):
        try:
            ver = verify_steps(
                clean_lines,
                language="en",
                problem_text=problem_eq,
                problem_equations=[problem_eq],
                is_final=True,
            )
            if ver.status == "unverified":
                step_unverified = True
            elif ver.status == "correct":
                step_verified_prefix = len(clean_lines)
                if eq_check is None:
                    eq_check = True
            elif ver.status == "incomplete":
                step_verified_prefix = len(clean_lines)
            elif ver.status == "incorrect":
                step_has_error = True
                step_verified_prefix = max((ver.first_wrong_line or 1) - 1, 0)
        except Exception:
            step_unverified = True

    if eq_check is None and step_unverified:
        marks = [
            CriterionMark(
                criterionId=str(r["id"]),
                label=str(r.get("label", r["id"])),
                awardedMarks=0.0,
                maxMarks=float(_q2(r["maxMarks"])),
                status="requires_review",
                evidence=final_ans,
                reason="Uncertain symbolic form — routed for teacher review rather than zero.",
            )
            for r in rubric_raw
        ]
        return (
            None,
            "requires_review",
            marks,
            "Answer requires manual teacher review (could not verify deterministically).",
            "verification_unavailable",
        )

    # Score rubric criteria using exact Decimal arithmetic (no double credit, bounded [0, max])
    seen_ids: set[str] = set()
    awarded_map: dict[str, Decimal] = {}
    criterion_marks: list[CriterionMark] = []
    total_awarded = _ZERO
    needs_review = False
    n_criteria = len(rubric_raw)

    for idx, crit in enumerate(rubric_raw):
        cid = str(crit["id"])
        if cid in seen_ids:
            continue
        seen_ids.add(cid)
        c_max = _q2(crit["maxMarks"])
        c_label = str(crit.get("label", cid))
        is_last = idx == n_criteria - 1
        depends_on = crit.get("dependsOn") or []
        follow_through = bool(crit.get("followThrough", False))

        # Full credit for verified final answer (accepts alternative valid paths!)
        if eq_check is True:
            award = c_max
            st = "awarded"
            ev = final_ans if is_last else (clean_lines[min(idx, len(clean_lines) - 1)] if clean_lines else final_ans)
            rsn = "Verified equivalent by SymPy."
        elif not is_last and step_verified_prefix > idx:
            award = c_max
            st = "awarded"
            ev = clean_lines[idx] if idx < len(clean_lines) else "Valid intermediate step"
            rsn = "Valid intermediate mathematical step verified by SymPy."
        elif not is_last and step_verified_prefix > 0 and idx == 0:
            award = c_max
            st = "awarded"
            ev = clean_lines[0]
            rsn = "Valid setup/first step verified by SymPy."
        elif eq_check is False and not step_has_error and step_verified_prefix >= len(clean_lines) and len(clean_lines) > 0:
            # Incomplete valid solution (e.g. lost one root in quadratic): award partial credit for valid steps only!
            award = c_max if not is_last else _ZERO
            st = "awarded" if not is_last else "not_awarded"
            ev = final_ans
            rsn = "Valid step so far." if not is_last else "Final answer is incomplete or missing root(s)."
        elif follow_through and depends_on and any(awarded_map.get(d, _ZERO) > _ZERO for d in depends_on) and clean_lines and step_has_error:
            # Explicit follow-through partial credit when student continues validly from earlier error
            award = _ZERO
            st = "not_awarded"
            ev = final_ans
            rsn = "Dependent step not credited because earlier step contained an error."
        elif eq_check is None:
            award = _ZERO
            st = "requires_review"
            ev = final_ans
            rsn = "Requires teacher review."
            needs_review = True
        else:
            award = _ZERO
            st = "not_awarded"
            ev = final_ans
            rsn = "Does not match verified expected result."

        # Strictly clamp to [0, c_max]
        award = max(_ZERO, min(c_max, award))
        awarded_map[cid] = award
        total_awarded += award
        criterion_marks.append(
            CriterionMark(
                criterionId=cid,
                label=c_label,
                awardedMarks=float(award),
                maxMarks=float(c_max),
                status=st,  # type: ignore[arg-type]
                evidence=ev,
                reason=rsn,
            )
        )

    total_awarded = max(_ZERO, min(max_m, total_awarded))
    if needs_review:
        return None, "requires_review", criterion_marks, "Partial automatic check completed; teacher review required.", "partially_verified"

    if total_awarded == max_m:
        return total_awarded, "evaluated", criterion_marks, "Full marks awarded via SymPy-verified rubric.", "sympy_verified"
    if total_awarded > _ZERO:
        return total_awarded, "evaluated", criterion_marks, f"Partial marks awarded ({total_awarded} / {max_m}).", "partially_verified"
    return _ZERO, "evaluated", criterion_marks, "Answer did not match verified criteria.", "incorrect_step"


def apply_teacher_mark_adjustment(
    db: Session,
    *,
    teacher_id: int,
    response_id: int,
    payload: MarkingAdjustmentRequest,
) -> ExamResponse:
    """Authorized teacher mark adjustment with immutable audit trail."""
    resp = db.get(ExamResponse, response_id)
    if resp is None:
        raise AppError(code="NOT_FOUND", message="Exam response not found.", status_code=status.HTTP_404_NOT_FOUND)
    sess = db.get(ExamSession, resp.session_id)
    if sess is None:
        raise AppError(code="NOT_FOUND", message="Exam session not found.", status_code=status.HTTP_404_NOT_FOUND)
    exam = db.get(ExamDefinition, sess.exam_id)
    if exam is None or exam.owner_id != teacher_id:
        raise AppError(code="FORBIDDEN", message="Only the owning teacher can adjust marks.", status_code=status.HTTP_403_FORBIDDEN)

    max_m = _q2(resp.max_score)
    adj = _q2(payload.adjustedScore)
    if adj < _ZERO or adj > max_m:
        raise AppError(
            code="INVALID_MARK",
            message=f"Adjusted score ({adj}) must be between 0 and question maximum ({max_m}).",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    prev_score = resp.approved_score if resp.approved_score is not None else resp.suggested_score
    audit = MarkingAdjustment(
        response_id=resp.id,
        teacher_id=teacher_id,
        previous_score=prev_score,
        adjusted_score=adj,
        reason=payload.reason.strip(),
        criterion_overrides_json=json.dumps(payload.criterionOverrides, ensure_ascii=False),
        created_at=_utcnow(),
    )
    db.add(audit)

    # Preserve suggested_score intact; record teacher decision in approved_score
    resp.approved_score = adj
    resp.status = "adjusted"
    resp.feedback_text = f"Teacher adjusted mark to {adj}/{max_m}: {payload.reason.strip()}"
    resp.updated_at = _utcnow()

    # Recompute session total cleanly using approved_score ?? suggested_score
    all_resps = list(db.scalars(select(ExamResponse).where(ExamResponse.session_id == sess.id)).all())
    total = _ZERO
    still_review = False
    for r in all_resps:
        effective = r.approved_score if r.approved_score is not None else r.suggested_score
        if effective is None or r.status == "requires_review":
            still_review = True
        else:
            total += _q2(effective)
    sess.total_score = total
    sess.requires_manual_review = still_review
    sess.status = "requires_review" if still_review else "evaluated"
    db.commit()
    db.refresh(resp)
    return resp
