"""Unified AxiomArc Learning DNA, Graph Studio, Math Motion, and Learning Replay endpoints."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import Settings
from backend.core.errors import AppError
from backend.core.rate_limit import enforce_rate_limit
from backend.dependencies import (
    UserContext,
    get_app_settings,
    get_current_user,
    get_db_session,
)
from backend.schemas.common import Language
from backend.schemas.learning_dna import (
    GraphEvaluateRequest,
    GraphEvaluateResponse,
    LearningDNAPreferencesUpdate,
    LearningDNAResponse,
    MathMotionRequest,
    MathMotionResponse,
    ReplayAttemptSummary,
    ReplayDetailResponse,
    TeachingModeItem,
)
from backend.services.exam_studio_service import get_active_exam_locked_problems
from backend.services.graph_engine import evaluate_graph_request
from backend.services.learning_dna_service import (
    build_learning_dna_dashboard,
    reset_user_learning_dna,
)
from backend.services.learning_replay import get_attempt_replay, list_replay_attempts
from backend.services.math_motion import build_math_motion
from backend.services.teaching_modes import list_teaching_modes
from database.models import Attempt, User

router = APIRouter(tags=["learning-dna"])


def _actor_pk(user: UserContext) -> int:
    try:
        return int(user.user_id)
    except ValueError as exc:
        raise AppError(
            code="INVALID_USER",
            message="Authenticated user ID is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


def _resolve_active_locked_problems(
    db: Session,
    *,
    owner_id: int,
    attempt_id: str | None,
    active_problem: str | None = None,
) -> tuple[bool, list[str]]:
    """Inspect authoritative DB attempt lock state plus recent locked attempts."""
    locked_problems: list[str] = []
    is_locked = False

    if attempt_id:
        att = db.scalar(select(Attempt).where(Attempt.public_id == attempt_id))
        if att is not None:
            if att.student_id != owner_id:
                raise AppError(
                    code="FORBIDDEN",
                    message="You do not have access to this attempt.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            if att.answer_locked:
                is_locked = True
                pt = (att.confirmed_problem_text or att.extracted_problem_text or att.problem_text or "").strip()
                if pt:
                    locked_problems.append(pt)

    # Query ALL active locked attempts for this owner so creating newer attempts can NEVER evict older locked problems.
    recent_locked = list(
        db.scalars(
            select(Attempt)
            .where(Attempt.student_id == owner_id, Attempt.answer_locked.is_(True))
            .order_by(Attempt.updated_at.desc(), Attempt.id.desc())
        ).all()
    )
    for att in recent_locked:
        pt = (att.confirmed_problem_text or att.extracted_problem_text or att.problem_text or "").strip()
        if pt and pt not in locked_problems:
            locked_problems.append(pt)
            is_locked = True

    # Also lock ALL active protected exam session prompts so Graph Studio / Math Motion cannot leak exam answers!
    exam_locked = get_active_exam_locked_problems(db, user_id=owner_id)
    for ep in exam_locked:
        if ep not in locked_problems:
            locked_problems.append(ep)
            is_locked = True

    if active_problem and active_problem.strip() and is_locked:
        ap = active_problem.strip()
        if ap not in locked_problems:
            locked_problems.append(ap)

    return is_locked, locked_problems


@router.get("/learning-dna", response_model=LearningDNAResponse)
def get_learning_dna(
    language: Language | None = Query(default=None),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> LearningDNAResponse:
    """Return owner-isolated Learning DNA dashboard (Mistake DNA, Knowledge Atlas, Adaptive Plan)."""
    uid = _actor_pk(user)
    db_user = db.get(User, uid)
    if db_user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authenticated user not found.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    lang = language or db_user.language or "en"
    return build_learning_dna_dashboard(db, user=db_user, language=lang)


@router.patch("/learning-dna/preferences", response_model=LearningDNAResponse)
def update_learning_dna_preferences(
    payload: LearningDNAPreferencesUpdate,
    language: Language | None = Query(default=None),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> LearningDNAResponse:
    """Persist active AI teaching mode and personalization toggle on the user account."""
    uid = _actor_pk(user)
    db_user = db.get(User, uid)
    if db_user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authenticated user not found.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if payload.teachingMode is not None:
        db_user.teaching_mode = payload.teachingMode
    if payload.personalizationEnabled is not None:
        db_user.personalization_enabled = payload.personalizationEnabled
    db.commit()
    db.refresh(db_user)
    lang = language or db_user.language or "en"
    return build_learning_dna_dashboard(db, user=db_user, language=lang)


@router.post("/learning-dna/reset", response_model=LearningDNAResponse)
def reset_learning_dna(
    language: Language | None = Query(default=None),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> LearningDNAResponse:
    """Reset derived Learning DNA records ONLY (never deletes classroom records or attempts)."""
    uid = _actor_pk(user)
    db_user = db.get(User, uid)
    if db_user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authenticated user not found.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    reset_user_learning_dna(db, user_id=uid)
    lang = language or db_user.language or "en"
    return build_learning_dna_dashboard(db, user=db_user, language=lang)


@router.get("/learning-dna/teaching-modes", response_model=list[TeachingModeItem])
def get_teaching_modes(
    language: Language = Query(default="en"),
    _user: UserContext = Depends(get_current_user),
) -> list[TeachingModeItem]:
    """Return bilingual list of supported AI Teaching Modes."""
    return [TeachingModeItem(**m) for m in list_teaching_modes(language)]


@router.get("/learning-dna/replay", response_model=list[ReplayAttemptSummary])
def list_learning_replay(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[ReplayAttemptSummary]:
    """List owned attempts available for chronological Learning Replay."""
    return list_replay_attempts(db, user_id=_actor_pk(user))


@router.get(
    "/learning-dna/replay/{attempt_id}",
    response_model=ReplayDetailResponse,
)
def get_learning_replay_detail(
    attempt_id: str = Path(..., min_length=1, max_length=64),
    language: Language | None = Query(default=None),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ReplayDetailResponse:
    """Return immutable chronological Learning Replay timeline for one owned attempt."""
    lang = language or user.language or "en"
    return get_attempt_replay(
        db,
        user_id=_actor_pk(user),
        attempt_ref=attempt_id,
        language=lang,
    )


@router.post("/graph/evaluate", response_model=GraphEvaluateResponse)
async def evaluate_graph(
    payload: GraphEvaluateRequest,
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> GraphEvaluateResponse:
    """Validate, sample, and compare safe functions with PS-4 answer-lock guard."""
    enforce_rate_limit(
        settings=settings,
        key=f"graph:user:{user.user_id}",
        limit=120,
        message="Too many graph requests. Please wait a moment.",
    )
    is_locked, locked_problems = _resolve_active_locked_problems(
        db,
        owner_id=_actor_pk(user),
        attempt_id=payload.attemptId,
        active_problem=payload.activeProblem,
    )
    return await asyncio.to_thread(
        evaluate_graph_request,
        payload,
        locked_problems=locked_problems,
        is_answer_locked=is_locked,
    )


@router.post("/motion/build", response_model=MathMotionResponse)
async def build_motion(
    payload: MathMotionRequest,
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> MathMotionResponse:
    """Build SymPy-validated step animation frames with PS-4 answer-lock protection."""
    enforce_rate_limit(
        settings=settings,
        key=f"motion:user:{user.user_id}",
        limit=120,
        message="Too many step-animation requests. Please wait a moment.",
    )
    is_locked = True
    owner_id = _actor_pk(user)
    if payload.attemptId:
        att = db.scalar(select(Attempt).where(Attempt.public_id == payload.attemptId))
        if att is not None:
            if att.student_id != owner_id:
                raise AppError(
                    code="FORBIDDEN",
                    message="You do not have access to this attempt.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            is_locked = bool(att.answer_locked)
    if get_active_exam_locked_problems(db, user_id=owner_id):
        is_locked = True
    return await asyncio.to_thread(
        build_math_motion,
        payload,
        is_answer_locked=is_locked,
    )
