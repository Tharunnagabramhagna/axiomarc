"""Attempt lifecycle, extraction confirmation, step checking, and history service."""

import asyncio
from datetime import datetime, timezone
import hashlib
import json
from typing import Any
from uuid import uuid4

from fastapi import status

from backend.core.errors import AppError
from backend.schemas.attempts import (
    AttemptCheckRequest,
    AttemptCheckResponse,
    AttemptConfirmRequest,
    AttemptCreateRequest,
    AttemptRevealResponse,
    AttemptSubmitResponse,
    AttemptSummary,
    AttemptUpdateRequest,
)
from backend.schemas.history import HistoryMode, HistoryResponse
from backend.services.attempt_repository import (
    AttemptRecord,
    AttemptRepository,
    InsightsRepository,
    encode_last_checked_lines,
    is_duplicate_check,
)
from backend.services.hint_ladder import (
    HINT_LADDER_LENGTH,
    get_progressive_hint,
    solve_confirmed_final_answer,
)
from backend.services.learning_dna_service import (
    build_step_verdicts,
    derive_provenance,
    record_learning_event,
)
from backend.services.localization import (
    translate_category,
    translate_outcome,
    translate_status,
    translate_verification,
)
from backend.services.math_verifier import verify_steps
from backend.services.tutor_service import TutorService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_summary(record: AttemptRecord) -> AttemptSummary:
    is_confirmed = record.confirmation_status == "confirmed"
    problem_text = (
        record.confirmed_problem_text if is_confirmed else record.extracted_problem_text
    )
    equations = record.confirmed_equations if is_confirmed else record.extracted_equations
    lines = record.confirmed_lines if is_confirmed else record.extracted_lines
    return AttemptSummary(
        id=record.id,
        ownerId=record.owner_id,
        mode=record.mode,
        classId=record.class_id,
        assignmentId=record.assignment_id,
        questionId=record.question_id,
        problemText=problem_text,
        equations=list(equations),
        lines=list(lines),
        extractedProblemText=record.extracted_problem_text,
        extractedEquations=list(record.extracted_equations),
        extractedLines=list(record.extracted_lines),
        confirmationStatus=record.confirmation_status,
        isConfirmed=is_confirmed,
        language=record.language,
        status=record.status,
        attemptCount=record.attempt_count,
        hintProgress=record.hint_progress,
        answerLocked=record.answer_locked,
        version=record.version,
        createdAt=record.created_at,
        updatedAt=record.updated_at,
        submittedAt=record.submitted_at,
    )


class AttemptService:
    """Coordinates attempt state, confirmation, SymPy checking, and answer-reveal rules."""

    def __init__(
        self,
        repository: AttemptRepository,
        insights_repository: InsightsRepository | None = None,
        tutor_service: TutorService | None = None,
        session_factory: Any | None = None,
    ) -> None:
        self._repo = repository
        self._insights_repo = insights_repository
        self._tutor_service = tutor_service
        self._session_factory = session_factory

    async def _get_owned_attempt(self, attempt_id: str, actor_id: str) -> AttemptRecord:
        record = await self._repo.get_attempt(attempt_id)
        if record is None:
            raise AppError(
                code="ATTEMPT_NOT_FOUND",
                message="Attempt not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if record.owner_id != actor_id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not have permission to access this attempt.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return record

    async def create_attempt(
        self, actor_id: str, payload: AttemptCreateRequest
    ) -> AttemptSummary:
        """Start a new class or private practice attempt awaiting confirmation."""
        if payload.mode == "class" and not (payload.assignmentId and payload.assignmentId.strip()):
            raise AppError(
                code="ASSIGNMENT_REQUIRED",
                message="Class attempts require an assignmentId.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        now = _utcnow()
        cleaned_equations = [e.strip() for e in payload.equations if e.strip()]
        cleaned_lines = [line.strip() for line in payload.lines if line.strip()]
        record = AttemptRecord(
            id=payload.id.strip() if payload.id and payload.id.strip() else str(uuid4()),
            owner_id=actor_id,
            mode=payload.mode,
            class_id=payload.classId,
            assignment_id=payload.assignmentId,
            question_id=payload.questionId,
            extracted_problem_text=payload.problemText.strip(),
            extracted_equations=cleaned_equations,
            extracted_lines=cleaned_lines,
            confirmation_status="awaiting_confirmation",
            language=payload.language,
            status="draft",
            attempt_count=0,
            hint_progress=0,
            answer_locked=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        saved = await self._repo.create_attempt(record)
        return _to_summary(saved)

    async def get_attempt(self, attempt_id: str, actor_id: str) -> AttemptSummary:
        """Resume an owned attempt."""
        record = await self._get_owned_attempt(attempt_id, actor_id)
        return _to_summary(record)

    async def update_attempt(
        self, attempt_id: str, actor_id: str, payload: AttemptUpdateRequest
    ) -> AttemptSummary:
        """Save draft working or switch language without losing progress."""
        record = await self._get_owned_attempt(attempt_id, actor_id)
        if record.status == "submitted":
            raise AppError(
                code="ATTEMPT_ALREADY_SUBMITTED",
                message="Submitted attempts cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if payload.expectedVersion is not None and record.version != payload.expectedVersion:
            raise AppError(
                code="VERSION_CONFLICT",
                message="This attempt changed. Reopen it before saving again.",
                status_code=status.HTTP_409_CONFLICT,
            )
        record.expected_version = payload.expectedVersion

        if payload.language is not None:
            record.language = payload.language

        is_confirmed = record.confirmation_status == "confirmed"
        if payload.problemText is not None:
            cleaned_problem = payload.problemText.strip()
            if is_confirmed:
                record.confirmed_problem_text = cleaned_problem
            else:
                record.extracted_problem_text = cleaned_problem
        if payload.equations is not None:
            cleaned_eqs = [e.strip() for e in payload.equations if e.strip()]
            if is_confirmed:
                record.confirmed_equations = cleaned_eqs
            else:
                record.extracted_equations = cleaned_eqs
        if payload.lines is not None:
            cleaned_lines = [line.strip() for line in payload.lines if line.strip()]
            if is_confirmed:
                record.confirmed_lines = cleaned_lines
            else:
                record.extracted_lines = cleaned_lines

        record.updated_at = _utcnow()
        record.bump_version = True
        saved = await self._repo.save_attempt(record)
        return _to_summary(saved)

    async def confirm_attempt(
        self, attempt_id: str, actor_id: str, payload: AttemptConfirmRequest
    ) -> AttemptSummary:
        """Save student-confirmed problem statement, equations, and working."""
        record = await self._get_owned_attempt(attempt_id, actor_id)
        if record.status == "submitted":
            raise AppError(
                code="ATTEMPT_ALREADY_SUBMITTED",
                message="Submitted attempts cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )

        record.confirmed_problem_text = payload.problemText
        record.confirmed_equations = list(payload.equations)
        record.confirmed_lines = list(payload.lines)
        record.confirmation_status = "confirmed"
        if payload.language is not None:
            record.language = payload.language
        if record.status == "draft":
            record.status = "in_progress"
        record.updated_at = _utcnow()
        record.bump_version = True

        saved = await self._repo.save_attempt(record)
        return _to_summary(saved)

    async def check_attempt(
        self, attempt_id: str, actor_id: str, payload: AttemptCheckRequest
    ) -> AttemptCheckResponse:
        """Verify confirmed lines step by step with request-level idempotency."""
        record = await self._get_owned_attempt(attempt_id, actor_id)
        if record.confirmation_status != "confirmed":
            raise AppError(
                code="CONFIRMATION_REQUIRED",
                message="Confirm or correct the extracted problem and working before verification.",
                status_code=status.HTTP_409_CONFLICT,
            )

        payload_hash = hashlib.sha256(
            json.dumps(
                {
                    "lines": payload.lines,
                    "language": payload.language,
                    "isFinal": payload.isFinal,
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()

        if payload.request_id is not None:
            stored = await self._repo.get_idempotent_check(record.id, payload.request_id)
            if stored is not None:
                if stored.payload_hash == payload_hash:
                    return AttemptCheckResponse.model_validate(stored.response_data)
                raise AppError(
                    code="REQUEST_ID_CONFLICT",
                    message="This request_id was already used with a different check payload.",
                    status_code=status.HTTP_409_CONFLICT,
                )

        if record.status == "submitted":
            raise AppError(
                code="ATTEMPT_ALREADY_SUBMITTED",
                message="Submitted attempts cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )

        result = await asyncio.to_thread(
            verify_steps,
            payload.lines,
            language=payload.language,
            problem_text=record.confirmed_problem_text,
            problem_equations=record.confirmed_equations,
            is_final=payload.isFinal,
        )
        is_duplicate = is_duplicate_check(
            payload.lines,
            record.last_checked_lines,
            is_final=payload.isFinal,
            status_val=result.status,
        )

        record.confirmed_lines = list(payload.lines)
        record.language = payload.language
        if not is_duplicate and result.status != "unverified":
            record.attempt_count += 1
            if result.status in ("incorrect", "incomplete"):
                record.hint_progress = min(record.hint_progress + 1, HINT_LADDER_LENGTH)
            record.last_checked_lines = encode_last_checked_lines(
                payload.lines,
                is_final=payload.isFinal,
                status_val=result.status,
            )

        if record.status == "draft":
            record.status = "in_progress"
        record.updated_at = _utcnow()

        needs_hint = result.status in ("incorrect", "incomplete")
        hint_level = max(record.hint_progress, 1) if needs_hint else 0
        base_hint = (
            get_progressive_hint(
                result.category,
                hint_level,
                payload.language,
                hint_key=result.hint_key,
            )
            if needs_hint
            else None
        )
        base_explanation = result.explanation
        if needs_hint and self._tutor_service is not None:
            forbidden_answer = await asyncio.to_thread(
                solve_confirmed_final_answer,
                list(record.confirmed_equations)
                + ([record.confirmed_problem_text] if record.confirmed_problem_text else []),
                record.confirmed_lines,
            )
            hint, explanation = await self._tutor_service.generate_grounded_feedback(
                problem_text=record.confirmed_problem_text,
                lines=payload.lines,
                status_val=result.status,
                first_wrong_line=result.first_wrong_line,
                category=result.category,
                language=payload.language,
                base_hint=base_hint,
                base_explanation=base_explanation,
                forbidden_answer=forbidden_answer,
            )
        else:
            hint, explanation = base_hint, base_explanation

        provenance_state = derive_provenance(
            status_val=result.status,
            outcome=result.outcome,
            verification=result.verification,
            answer_locked=record.answer_locked,
        )
        step_verdicts = build_step_verdicts(
            list(payload.lines),
            status_val=result.status,
            first_wrong_line=result.first_wrong_line,
            outcome=result.outcome,
            explanation=explanation,
            language=payload.language,
            include_text=False,
        )
        response_obj = AttemptCheckResponse(
            status=result.status,
            outcome=result.outcome,
            outcomeLabel=translate_outcome(result.outcome, payload.language),
            firstWrongLine=result.first_wrong_line,
            category=result.category,
            categoryLabel=translate_category(result.category, payload.language),
            hint=hint,
            answerLocked=record.answer_locked,
            explanation=explanation,
            nextAction=result.next_action,
            domain=result.domain,
            verification=result.verification,
            statusLabel=translate_status(result.status, payload.language),
            verificationLabel=translate_verification(result.verification, payload.language),
            language=payload.language,
            attemptCount=record.attempt_count,
            hintProgress=record.hint_progress,
            hintLevel=hint_level,
            hintLadderCompleted=record.hint_progress >= HINT_LADDER_LENGTH,
            provenance=provenance_state,
            stepVerdicts=step_verdicts,
        )

        misconception_category: str | None = None
        if result.status == "incorrect" and result.category:
            misconception_category = result.category
        elif result.status == "unverified":
            misconception_category = "UNSUPPORTED_STEP"

        was_dup, committed_resp = await self._repo.commit_check_and_save_attempt(
            record,
            request_id=payload.request_id,
            payload_hash=payload_hash,
            response_data=response_obj.model_dump(mode="json"),
            step_number=result.first_wrong_line or 1,
            is_correct=(result.status == "correct"),
            misconception_category=misconception_category,
            hint=hint,
            checked_lines=list(payload.lines),
            status_val=result.status,
            is_final=payload.isFinal,
            hint_ladder_length=HINT_LADDER_LENGTH,
        )
        if (
            not was_dup
            and not is_duplicate
            and self._session_factory is not None
            and actor_id.isdigit()
        ):
            try:
                with self._session_factory() as dna_db:
                    record_learning_event(
                        dna_db,
                        user_id=int(actor_id),
                        attempt_public_id=record.id,
                        request_id=payload.request_id,
                        context_mode="assignment" if record.mode == "class" else "private",
                        event_type="final_check" if payload.isFinal else "step_check",
                        problem_text=record.confirmed_problem_text,
                        lines=list(payload.lines),
                        outcome=result.outcome,
                        is_verified=(result.status != "unverified"),
                        first_wrong_line=result.first_wrong_line,
                        mistake_category=misconception_category,
                        hint_used=bool(needs_hint and hint),
                        hint_level=hint_level,
                        is_completed=(result.outcome == "complete_and_correct"),
                        provenance=provenance_state,
                    )
            except Exception:
                # Never fail a valid mathematical check if derived analytics bookkeeping hits contention.
                pass

        if committed_resp is not None:
            return AttemptCheckResponse.model_validate(committed_resp)

        return response_obj

    async def reveal_attempt(self, attempt_id: str, actor_id: str) -> AttemptRevealResponse:
        """Explicitly reveal the final answer only when server-side unlock rules pass."""
        record = await self._get_owned_attempt(attempt_id, actor_id)
        if record.status == "submitted":
            raise AppError(
                code="ATTEMPT_ALREADY_SUBMITTED",
                message="Submitted attempts cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )
        if record.confirmation_status != "confirmed":
            raise AppError(
                code="CONFIRMATION_REQUIRED",
                message="Confirm the problem before requesting a reveal.",
                status_code=status.HTTP_409_CONFLICT,
            )

        eligible = (record.attempt_count >= 3) or (
            record.hint_progress >= HINT_LADDER_LENGTH
        )
        if not eligible:
            return AttemptRevealResponse(
                attemptId=record.id,
                answerLocked=True,
                finalAnswer=None,
                reason=(
                    "Answer is locked until you complete 3 genuine attempts "
                    "or finish the 3-step hint ladder."
                ),
            )

        final_answer = await asyncio.to_thread(
            solve_confirmed_final_answer,
            list(record.confirmed_equations)
            + ([record.confirmed_problem_text] if record.confirmed_problem_text else []),
            record.confirmed_lines,
        )
        saved = await self._repo.unlock_attempt_if_eligible(
            record.id,
            actor_id,
            hint_ladder_length=HINT_LADDER_LENGTH,
        )
        if saved.answer_locked:
            return AttemptRevealResponse(
                attemptId=saved.id,
                answerLocked=True,
                finalAnswer=None,
                reason=(
                    "Answer is locked until you complete 3 genuine attempts "
                    "or finish the 3-step hint ladder."
                ),
            )
        if (
            saved.confirmed_equations != record.confirmed_equations
            or saved.confirmed_problem_text != record.confirmed_problem_text
            or saved.confirmed_lines != record.confirmed_lines
        ):
            final_answer = await asyncio.to_thread(
                solve_confirmed_final_answer,
                list(saved.confirmed_equations)
                + ([saved.confirmed_problem_text] if saved.confirmed_problem_text else []),
                saved.confirmed_lines,
            )

        return AttemptRevealResponse(
            attemptId=saved.id,
            answerLocked=False,
            finalAnswer=final_answer,
            reason=(
                "Unlocked after 3 genuine attempts."
                if saved.attempt_count >= 3
                else "Unlocked after completing the hint ladder."
            ),
        )

    async def submit_attempt(self, attempt_id: str, actor_id: str) -> AttemptSubmitResponse:
        """Finalize an owned attempt submission atomically."""
        saved = await self._repo.submit_attempt_atomic(attempt_id, actor_id)
        return AttemptSubmitResponse(
            attemptId=saved.id,
            status="submitted",
            submittedAt=saved.submitted_at or _utcnow(),
            version=saved.version,
        )

    async def list_history(self, actor_id: str, mode: HistoryMode) -> HistoryResponse:
        """Return owned attempt history separated by class or private mode."""
        records = await self._repo.list_attempts_by_owner(actor_id, mode)
        return HistoryResponse(
            mode=mode,
            items=[_to_summary(rec) for rec in records],
        )
