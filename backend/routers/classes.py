"""Classroom, join-code enrollment, capacity enforcement, roster, and assignment routes."""

from collections import defaultdict
import logging
import secrets
from uuid import uuid4

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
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
from backend.schemas.classes import (
    AssignmentDraftRequest,
    AssignmentItem,
    AssignmentPublishRequest,
    ClassRosterResponse,
    ClassRosterStudent,
    ClassroomItem,
    CreateClassRequest,
    EnrollmentStatus,
    JoinClassRequest,
    RegenerateCodeRequest,
    SchoolSnapshotResponse,
    UpdateClassRequest,
)
from database.models import Assignment, Class, Membership, Question, User, utc_now
from database.queries import get_class_by_join_code

router = APIRouter(tags=["classes"])
logger = logging.getLogger("axiomarc.classes")

# 31-character human-readable alphabet excluding ambiguous 0, O, 1, I, L (31^7 ~= 2.75e10 codes)
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_PREFIX = "ARC"
_CODE_RANDOM_LENGTH = 7
MAX_CODE_RETRIES = 8


def _generate_candidate_code() -> str:
    """Generate a cryptographically random, unambiguous 10-character classroom join code."""
    return _CODE_PREFIX + "".join(
        secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_RANDOM_LENGTH)
    )


def _actor_pk(user: UserContext) -> int:
    try:
        return int(user.user_id)
    except ValueError as exc:
        raise AppError(
            code="INVALID_USER",
            message="Authenticated user ID is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


def _resolve_class(
    db: Session, class_ref: str, *, for_update: bool = False
) -> Class | None:
    cleaned = class_ref.strip()
    if not cleaned:
        return None
    use_lock = for_update and db.bind is not None and db.bind.dialect.name != "sqlite"
    stmt = select(Class).where(Class.public_id == cleaned)
    if use_lock:
        stmt = stmt.with_for_update()
    row = db.scalar(stmt)
    if row is not None:
        return row
    if cleaned.isdigit():
        pk_stmt = select(Class).where(Class.id == int(cleaned))
        if use_lock:
            pk_stmt = pk_stmt.with_for_update()
        return db.scalar(pk_stmt)
    return None


def _resolve_assignment(db: Session, assignment_ref: str) -> Assignment | None:
    cleaned = assignment_ref.strip()
    if not cleaned:
        return None
    row = db.scalar(select(Assignment).where(Assignment.public_id == cleaned))
    if row is not None:
        return row
    if cleaned.isdigit():
        return db.get(Assignment, int(cleaned))
    return None


def _begin_sqlite_immediate(db: Session) -> None:
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        if db.in_transaction():
            db.rollback()
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _enrollment_status(
    *, enrollment_open: bool, student_count: int, max_students: int
) -> EnrollmentStatus:
    if not enrollment_open:
        return "paused"
    if student_count >= max_students:
        return "full"
    return "open"


def _classroom_to_item(
    room: Class,
    *,
    student_count: int | None,
    include_code: bool,
) -> ClassroomItem:
    remaining = (
        max(0, room.max_students - student_count)
        if student_count is not None
        else None
    )
    eff_count = student_count if student_count is not None else 0
    return ClassroomItem(
        id=room.public_id or str(room.id),
        name=room.name,
        code=room.join_code if include_code else None,
        maxStudents=room.max_students,
        studentCount=student_count,
        remainingSeats=remaining,
        enrollmentOpen=room.enrollment_open,
        enrollmentStatus=_enrollment_status(
            enrollment_open=room.enrollment_open,
            student_count=eff_count,
            max_students=room.max_students,
        ),
    )


def _load_prompts_by_assignment(
    db: Session, assignment_ids: list[int]
) -> dict[int, list[str]]:
    if not assignment_ids:
        return {}
    rows = db.execute(
        select(Question.assignment_id, Question.prompt)
        .where(Question.assignment_id.in_(assignment_ids))
        .order_by(Question.id.asc())
    ).all()
    grouped: dict[int, list[str]] = defaultdict(list)
    for aid, prompt in rows:
        grouped[int(aid)].append(prompt)
    return grouped


def _assignment_to_item(
    row: Assignment, class_ref: str, prompts: list[str]
) -> AssignmentItem:
    return AssignmentItem(
        id=row.public_id or str(row.id),
        classId=class_ref,
        title=row.title,
        questions=prompts,
        published=row.status == "published",
        version=row.version,
    )


def _check_idempotent_class_match(
    existing: Class, payload: CreateClassRequest, db: Session
) -> ClassroomItem:
    if (
        existing.name != payload.name
        or existing.max_students != payload.maxStudents
        or existing.enrollment_open != payload.enrollmentOpen
    ):
        raise AppError(
            code="REQUEST_ID_CONFLICT",
            message="This class creation requestId was already used with different details.",
            status_code=status.HTTP_409_CONFLICT,
        )
    count = int(
        db.scalar(
            select(func.count(Membership.id)).where(Membership.class_id == existing.id)
        )
        or 0
    )
    return _classroom_to_item(existing, student_count=count, include_code=True)


@router.get("/classes", response_model=SchoolSnapshotResponse)
def list_classes_and_assignments(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> SchoolSnapshotResponse:
    """Return classrooms and assignments scoped by authenticated user role."""
    actor_id = _actor_pk(user)
    if user.role == "teacher":
        rooms = list(
            db.scalars(
                select(Class)
                .where(Class.teacher_id == actor_id)
                .order_by(Class.id.asc())
            ).all()
        )
        room_ids = [room.id for room in rooms]
        student_counts: dict[int, int] = {}
        if room_ids:
            count_rows = db.execute(
                select(
                    Membership.class_id,
                    func.count(func.distinct(Membership.student_id)),
                )
                .where(Membership.class_id.in_(room_ids))
                .group_by(Membership.class_id)
            ).all()
            student_counts = {int(cid): int(cnt) for cid, cnt in count_rows}
        room_items = [
            _classroom_to_item(
                room,
                student_count=student_counts.get(room.id, 0),
                include_code=True,
            )
            for room in rooms
        ]
        room_id_map = {room.id: (room.public_id or str(room.id)) for room in rooms}
        if not rooms:
            return SchoolSnapshotResponse(rooms=[], assignments=[])
        assignments = list(
            db.scalars(
                select(Assignment)
                .where(Assignment.class_id.in_(list(room_id_map.keys())))
                .order_by(Assignment.id.asc())
            ).all()
        )
        prompts_map = _load_prompts_by_assignment(db, [a.id for a in assignments])
        return SchoolSnapshotResponse(
            rooms=room_items,
            assignments=[
                _assignment_to_item(
                    row, room_id_map[row.class_id], prompts_map.get(row.id, [])
                )
                for row in assignments
            ],
        )

    rooms = list(
        db.scalars(
            select(Class)
            .join(Membership, Membership.class_id == Class.id)
            .where(Membership.student_id == actor_id)
            .order_by(Class.id.asc())
        ).all()
    )
    room_items = [
        _classroom_to_item(room, student_count=None, include_code=False)
        for room in rooms
    ]
    room_id_map = {room.id: (room.public_id or str(room.id)) for room in rooms}
    if not rooms:
        return SchoolSnapshotResponse(rooms=[], assignments=[])

    assignments = list(
        db.scalars(
            select(Assignment)
            .where(
                Assignment.class_id.in_(list(room_id_map.keys())),
                Assignment.status == "published",
            )
            .order_by(Assignment.id.asc())
        ).all()
    )
    prompts_map = _load_prompts_by_assignment(db, [a.id for a in assignments])
    return SchoolSnapshotResponse(
        rooms=room_items,
        assignments=[
            _assignment_to_item(
                row, room_id_map[row.class_id], prompts_map.get(row.id, [])
            )
            for row in assignments
        ],
    )


def _is_unique_join_code_violation(exc: IntegrityError) -> bool:
    """Return True only when an IntegrityError stems from a classes.join_code uniqueness collision."""
    orig = getattr(exc, "orig", None)
    pgcode = getattr(orig, "pgcode", None) or getattr(orig, "sqlstate", None)
    diag = getattr(orig, "diag", None)
    constraint = getattr(diag, "constraint_name", None) if diag is not None else None
    if pgcode == "23505":
        if constraint and "join_code" not in constraint.lower():
            return False
        if constraint and "join_code" in constraint.lower():
            return True
    msg = str(orig or exc).lower()
    if "uq_classes_teacher_request" in msg or "teacher_id" in msg and "request_id" in msg:
        return False
    return "join_code" in msg or (
        pgcode == "23505" and "unique" in msg
    )


def _is_teacher_request_conflict(exc: IntegrityError) -> bool:
    """Return True when IntegrityError stems from uq_classes_teacher_request."""
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    constraint = getattr(diag, "constraint_name", None) if diag is not None else None
    if constraint and "uq_classes_teacher_request" in constraint.lower():
        return True
    msg = str(orig or exc).lower()
    return "uq_classes_teacher_request" in msg or (
        "classes.teacher_id" in msg and "classes.request_id" in msg
    )


@router.post("/classes", response_model=ClassroomItem, status_code=status.HTTP_201_CREATED)
def create_classroom(
    payload: CreateClassRequest,
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> ClassroomItem:
    """Create a teacher-owned class with globally DB-unique join code and capacity."""
    if user.role != "teacher":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only teachers can create classes.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    teacher_id = _actor_pk(user)
    enforce_rate_limit(
        settings=settings,
        key=f"class_create:user:{teacher_id}",
        limit=settings.rate_limit_class_create_per_min,
        message="Too many classroom creation requests. Wait a moment before creating another.",
    )

    if payload.requestId is not None:
        existing_req = db.scalar(
            select(Class).where(
                Class.teacher_id == teacher_id,
                Class.request_id == payload.requestId,
            )
        )
        if existing_req is not None:
            return _check_idempotent_class_match(existing_req, payload, db)

    last_exc: IntegrityError | None = None
    for attempt in range(1, MAX_CODE_RETRIES + 1):
        candidate_code = _generate_candidate_code().strip().upper()
        classroom = Class(
            teacher_id=teacher_id,
            name=payload.name,
            join_code=candidate_code,
            public_id=str(uuid4()),
            max_students=payload.maxStudents,
            enrollment_open=payload.enrollmentOpen,
            request_id=payload.requestId,
        )
        try:
            _begin_sqlite_immediate(db)
            db.add(classroom)
            db.commit()
            db.refresh(classroom)
            return _classroom_to_item(classroom, student_count=0, include_code=True)
        except IntegrityError as exc:
            db.rollback()
            last_exc = exc
            if payload.requestId is not None and _is_teacher_request_conflict(exc):
                existing_req = db.scalar(
                    select(Class).where(
                        Class.teacher_id == teacher_id,
                        Class.request_id == payload.requestId,
                    )
                )
                if existing_req is not None:
                    return _check_idempotent_class_match(existing_req, payload, db)
            if not _is_unique_join_code_violation(exc):
                raise
            logger.warning(
                "event=class_code_collision attempt=%s/%s teacher_id=%s",
                attempt,
                MAX_CODE_RETRIES,
                teacher_id,
            )

    logger.error(
        "event=class_code_generation_failed retries=%s teacher_id=%s err=%s",
        MAX_CODE_RETRIES,
        teacher_id,
        type(last_exc).__name__ if last_exc else "unknown",
    )
    raise AppError(
        code="CLASS_CODE_GENERATION_FAILED",
        message="Unable to allocate a unique class code right now. Please try again.",
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


@router.patch("/classes/{class_id}", response_model=ClassroomItem)
def update_classroom_settings(
    payload: UpdateClassRequest,
    class_id: str = Path(..., min_length=1, max_length=64),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ClassroomItem:
    """Update classroom capacity or pause/reopen enrollment (owner teacher only)."""
    if user.role != "teacher":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only teachers can manage classrooms.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    teacher_id = _actor_pk(user)
    try:
        _begin_sqlite_immediate(db)
        classroom = _resolve_class(db, class_id, for_update=True)
        if classroom is None:
            raise AppError(
                code="CLASS_NOT_FOUND",
                message="Classroom not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if classroom.teacher_id != teacher_id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not own this class.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        enrolled = int(
            db.scalar(
                select(func.count(Membership.id)).where(Membership.class_id == classroom.id)
            )
            or 0
        )
        if payload.maxStudents is not None:
            if payload.maxStudents < enrolled:
                logger.warning(
                    "event=capacity_reduction_rejected class_id=%s requested=%s enrolled=%s",
                    classroom.id,
                    payload.maxStudents,
                    enrolled,
                )
                raise AppError(
                    code="CAPACITY_BELOW_ENROLLMENT",
                    message=(
                        f"Cannot reduce capacity to {payload.maxStudents} because "
                        f"{enrolled} student(s) are already enrolled."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            classroom.max_students = payload.maxStudents

        if payload.enrollmentOpen is not None:
            classroom.enrollment_open = payload.enrollmentOpen

        db.commit()
        db.refresh(classroom)
        return _classroom_to_item(
            classroom, student_count=enrolled, include_code=True
        )
    except Exception:
        db.rollback()
        raise


@router.post("/classes/{class_id}/regenerate-code", response_model=ClassroomItem)
def regenerate_class_code(
    payload: RegenerateCodeRequest,
    class_id: str = Path(..., min_length=1, max_length=64),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ClassroomItem:
    """Atomically rotate a classroom's join code, invalidating the old code for new joins."""
    if user.role != "teacher":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only teachers can regenerate class codes.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if not payload.confirm:
        raise AppError(
            code="CONFIRMATION_REQUIRED",
            message="Confirm code regeneration before invalidating the existing join code.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    teacher_id = _actor_pk(user)

    for attempt in range(1, MAX_CODE_RETRIES + 1):
        try:
            _begin_sqlite_immediate(db)
            classroom = _resolve_class(db, class_id, for_update=True)
            if classroom is None:
                raise AppError(
                    code="CLASS_NOT_FOUND",
                    message="Classroom not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            if classroom.teacher_id != teacher_id:
                raise AppError(
                    code="FORBIDDEN",
                    message="You do not own this class.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )

            old_code = classroom.join_code
            candidate = _generate_candidate_code().strip().upper()
            while candidate == old_code:
                candidate = _generate_candidate_code().strip().upper()
            classroom.join_code = candidate
            db.commit()
            db.refresh(classroom)
            enrolled = int(
                db.scalar(
                    select(func.count(Membership.id)).where(
                        Membership.class_id == classroom.id
                    )
                )
                or 0
            )
            logger.info(
                "event=class_code_regenerated class_id=%s teacher_id=%s",
                classroom.id,
                teacher_id,
            )
            return _classroom_to_item(
                classroom, student_count=enrolled, include_code=True
            )
        except IntegrityError as exc:
            db.rollback()
            if not _is_unique_join_code_violation(exc):
                raise
            logger.warning(
                "event=class_code_collision action=regenerate attempt=%s/%s",
                attempt,
                MAX_CODE_RETRIES,
            )

    raise AppError(
        code="CLASS_CODE_GENERATION_FAILED",
        message="Unable to allocate a unique replacement class code right now.",
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


@router.get("/classes/{class_id}/students", response_model=ClassRosterResponse)
def get_classroom_roster(
    class_id: str = Path(..., min_length=1, max_length=64),
    page: int = Query(default=1, ge=1, le=10000),
    pageSize: int = Query(default=25, ge=1, le=100),
    q: str | None = Query(default=None, max_length=100),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ClassRosterResponse:
    """Return a paginated, searchable student roster strictly to the classroom's owning teacher."""
    if user.role != "teacher":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only teachers can inspect a classroom roster.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    teacher_id = _actor_pk(user)
    classroom = _resolve_class(db, class_id)
    if classroom is None:
        raise AppError(
            code="CLASS_NOT_FOUND",
            message="Classroom not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if classroom.teacher_id != teacher_id:
        raise AppError(
            code="FORBIDDEN",
            message="You do not own this class.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    enrolled_total = int(
        db.scalar(
            select(func.count(Membership.id)).where(Membership.class_id == classroom.id)
        )
        or 0
    )
    cleaned_q = (q or "").strip().lower()
    base_where = [Membership.class_id == classroom.id]
    if cleaned_q:
        escaped_q = (
            cleaned_q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        like_pat = f"%{escaped_q}%"
        search_pred = or_(
            func.lower(User.name).like(like_pat, escape="\\"),
            func.lower(User.email).like(like_pat, escape="\\"),
        )
        filtered_total = int(
            db.scalar(
                select(func.count(Membership.id))
                .join(User, Membership.student_id == User.id)
                .where(*base_where, search_pred)
            )
            or 0
        )
        rows_stmt = (
            select(User.id, User.name, User.email, Membership.joined_at)
            .join(Membership, Membership.student_id == User.id)
            .where(*base_where, search_pred)
        )
    else:
        filtered_total = enrolled_total
        rows_stmt = (
            select(User.id, User.name, User.email, Membership.joined_at)
            .join(Membership, Membership.student_id == User.id)
            .where(*base_where)
        )

    offset = (page - 1) * pageSize
    rows = db.execute(
        rows_stmt
        .order_by(Membership.joined_at.asc(), Membership.id.asc())
        .offset(offset)
        .limit(pageSize)
    ).all()

    return ClassRosterResponse(
        classId=classroom.public_id or str(classroom.id),
        name=classroom.name,
        code=classroom.join_code,
        maxStudents=classroom.max_students,
        studentCount=enrolled_total,
        remainingSeats=max(0, classroom.max_students - enrolled_total),
        enrollmentOpen=classroom.enrollment_open,
        enrollmentStatus=_enrollment_status(
            enrollment_open=classroom.enrollment_open,
            student_count=enrolled_total,
            max_students=classroom.max_students,
        ),
        page=page,
        pageSize=pageSize,
        total=filtered_total,
        items=[
            ClassRosterStudent(
                id=str(uid),
                name=name or email.split("@")[0],
                email=email,
                joinedAt=joined_at,
            )
            for uid, name, email, joined_at in rows
        ],
    )


@router.post("/classes/join", response_model=ClassroomItem)
def join_classroom(
    payload: JoinClassRequest,
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> ClassroomItem:
    """Enroll a student in a class atomically enforcing enrollment_open and max_students."""
    if user.role != "student":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only student accounts can join a class. Your active session is currently a teacher account.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    student_id = _actor_pk(user)
    fail_key = f"join_fail:user:{student_id}"
    enforce_rate_limit(
        settings=settings,
        key=fail_key,
        limit=settings.rate_limit_join_fail_per_min,
        message="Too many invalid class code attempts. Please wait a minute before trying again.",
        record_hit=False,
    )

    try:
        _begin_sqlite_immediate(db)
        classroom = get_class_by_join_code(db, payload.code, for_update=True)
        if classroom is None:
            enforce_rate_limit(
                settings=settings,
                key=fail_key,
                limit=settings.rate_limit_join_fail_per_min,
                message="Too many invalid class code attempts. Please wait a minute before trying again.",
                record_hit=True,
            )
            raise AppError(
                code="CLASS_CODE_NOT_FOUND",
                message="Class code not found. Check the code with your teacher.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        existing = db.scalar(
            select(Membership).where(
                Membership.class_id == classroom.id,
                Membership.student_id == student_id,
            )
        )
        if existing is not None:
            raise AppError(
                code="ALREADY_ENROLLED",
                message="You are already enrolled in this class.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if not classroom.enrollment_open:
            logger.info(
                "event=enrollment_paused_rejected class_id=%s student_id=%s",
                classroom.id,
                student_id,
            )
            raise AppError(
                code="ENROLLMENT_PAUSED",
                message="Enrollment for this class is currently paused by the teacher.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        current_count = int(
            db.scalar(
                select(func.count(Membership.id)).where(
                    Membership.class_id == classroom.id
                )
            )
            or 0
        )
        if current_count >= classroom.max_students:
            logger.info(
                "event=capacity_rejected class_id=%s max_students=%s enrolled=%s",
                classroom.id,
                classroom.max_students,
                current_count,
            )
            raise AppError(
                code="CLASSROOM_FULL",
                message=(
                    f"This classroom is full ({classroom.max_students}/"
                    f"{classroom.max_students} students enrolled)."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        membership = Membership(class_id=classroom.id, student_id=student_id)
        db.add(membership)
        db.commit()
        return _classroom_to_item(
            classroom,
            student_count=None,
            include_code=False,
        )
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="ALREADY_ENROLLED",
            message="You are already enrolled in this class.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    except Exception:
        db.rollback()
        raise


@router.post("/assignments/draft", response_model=AssignmentItem)
def save_assignment_draft(
    payload: AssignmentDraftRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> AssignmentItem:
    """Create or update a draft assignment owned by the authenticated teacher."""
    if user.role != "teacher":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only teachers can manage assignments.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if payload.published:
        raise AppError(
            code="FORBIDDEN",
            message="Use the publish endpoint to publish an assignment.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    teacher_id = _actor_pk(user)
    classroom = _resolve_class(db, payload.classId)
    if classroom is None or classroom.teacher_id != teacher_id:
        raise AppError(
            code="FORBIDDEN",
            message="You do not own this class.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    class_ref = classroom.public_id or str(classroom.id)

    existing = _resolve_assignment(db, payload.id)
    if existing is None:
        if payload.version != 0:
            raise AppError(
                code="VERSION_CONFLICT",
                message="Assignment version conflict.",
                status_code=status.HTTP_409_CONFLICT,
            )
        assignment = Assignment(
            class_id=classroom.id,
            public_id=payload.id,
            title=payload.title,
            status="draft",
            version=1,
        )
        db.add(assignment)
        db.flush()
        db.add_all(
            [
                Question(assignment_id=assignment.id, prompt=prompt, answer_key="")
                for prompt in payload.questions
            ]
        )
        db.commit()
        db.refresh(assignment)
        return _assignment_to_item(assignment, class_ref, list(payload.questions))

    if existing.class_id != classroom.id:
        raise AppError(
            code="FORBIDDEN",
            message="Assignment does not belong to the specified class.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if existing.status != "draft" or existing.version != payload.version:
        raise AppError(
            code="VERSION_CONFLICT",
            message="Published or stale assignments cannot be overwritten.",
            status_code=status.HTTP_409_CONFLICT,
        )

    existing.title = payload.title
    existing.version += 1
    db.execute(delete(Question).where(Question.assignment_id == existing.id))
    db.add_all(
        [
            Question(assignment_id=existing.id, prompt=prompt, answer_key="")
            for prompt in payload.questions
        ]
    )
    db.commit()
    db.refresh(existing)
    return _assignment_to_item(existing, class_ref, list(payload.questions))


@router.post("/assignments/{assignment_id}/publish", response_model=AssignmentItem)
def publish_assignment_route(
    payload: AssignmentPublishRequest,
    assignment_id: str = Path(..., min_length=1, max_length=64),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> AssignmentItem:
    """Publish a draft assignment so enrolled students can view its questions."""
    if user.role != "teacher":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only teachers can publish assignments.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    teacher_id = _actor_pk(user)
    assignment = _resolve_assignment(db, assignment_id)
    if assignment is None:
        raise AppError(
            code="ASSIGNMENT_NOT_FOUND",
            message="Assignment not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    classroom = db.get(Class, assignment.class_id)
    if classroom is None or classroom.teacher_id != teacher_id:
        raise AppError(
            code="FORBIDDEN",
            message="You do not own this assignment.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if assignment.status != "draft" or assignment.version != payload.version:
        raise AppError(
            code="VERSION_CONFLICT",
            message="Assignment is already published or stale.",
            status_code=status.HTTP_409_CONFLICT,
        )

    assignment.status = "published"
    assignment.published_at = utc_now()
    assignment.version += 1
    db.commit()
    db.refresh(assignment)
    class_ref = classroom.public_id or str(classroom.id)
    prompts_map = _load_prompts_by_assignment(db, [assignment.id])
    return _assignment_to_item(assignment, class_ref, prompts_map.get(assignment.id, []))
