"""Classroom, join-code enrollment, and assignment draft/publish routes."""

import secrets
import string
from uuid import uuid4

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.dependencies import (
    UserContext,
    get_current_user,
    get_db_session,
)
from backend.schemas.classes import (
    AssignmentDraftRequest,
    AssignmentItem,
    AssignmentPublishRequest,
    ClassroomItem,
    CreateClassRequest,
    JoinClassRequest,
    SchoolSnapshotResponse,
)
from database.models import Assignment, Class, Membership, Question
from database.queries import (
    add_question,
    add_student_to_class,
    create_assignment,
    create_class,
    get_class_by_join_code,
    publish_assignment,
)

router = APIRouter(tags=["classes"])

_CODE_ALPHABET = string.ascii_uppercase + string.digits


def _generate_join_code(db: Session) -> str:
    for _ in range(12):
        candidate = "ARC" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(5))
        if get_class_by_join_code(db, candidate) is None:
            return candidate
    return uuid4().hex[:8].upper()


def _resolve_class(db: Session, class_ref: str) -> Class | None:
    cleaned = class_ref.strip()
    if not cleaned:
        return None
    row = db.scalar(select(Class).where(Class.public_id == cleaned))
    if row is not None:
        return row
    if cleaned.isdigit():
        return db.get(Class, int(cleaned))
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


def _assignment_to_item(db: Session, row: Assignment, class_ref: str) -> AssignmentItem:
    prompts = list(
        db.scalars(
            select(Question.prompt)
            .where(Question.assignment_id == row.id)
            .order_by(Question.id.asc())
        ).all()
    )
    return AssignmentItem(
        id=row.public_id or str(row.id),
        classId=class_ref,
        title=row.title,
        questions=prompts,
        published=row.status == "published",
        version=row.version,
    )


@router.get("/classes", response_model=SchoolSnapshotResponse)
async def list_classes_and_assignments(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> SchoolSnapshotResponse:
    """Return classrooms and assignments scoped by authenticated user role."""
    actor_id = int(user.user_id)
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
            ClassroomItem(
                id=room.public_id or str(room.id),
                name=room.name,
                code=room.join_code,
                studentCount=student_counts.get(room.id, 0),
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
        return SchoolSnapshotResponse(
            rooms=room_items,
            assignments=[
                _assignment_to_item(db, row, room_id_map[row.class_id])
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
        ClassroomItem(
            id=room.public_id or str(room.id),
            name=room.name,
            code=None,
        )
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
    return SchoolSnapshotResponse(
        rooms=room_items,
        assignments=[
            _assignment_to_item(db, row, room_id_map[row.class_id])
            for row in assignments
        ],
    )


@router.post("/classes", response_model=ClassroomItem, status_code=status.HTTP_201_CREATED)
async def create_classroom(
    payload: CreateClassRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ClassroomItem:
    """Create a teacher-owned class with a unique join code."""
    if user.role != "teacher":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only teachers can create classes.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    classroom = create_class(
        db,
        teacher_id=int(user.user_id),
        name=payload.name,
        join_code=_generate_join_code(db),
    )
    classroom.public_id = str(uuid4())
    db.commit()
    db.refresh(classroom)
    return ClassroomItem(
        id=classroom.public_id or str(classroom.id),
        name=classroom.name,
        code=classroom.join_code,
        studentCount=0,
    )


@router.post("/classes/join", response_model=ClassroomItem)
async def join_classroom(
    payload: JoinClassRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ClassroomItem:
    """Enroll a student in a class using a join code (never grants teacher access)."""
    if user.role != "student":
        raise AppError(
            code="ROLE_FORBIDDEN",
            message="Only student accounts can join a class. Your active session is currently a teacher account.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    classroom = get_class_by_join_code(db, payload.code)
    if classroom is None:
        raise AppError(
            code="CLASS_CODE_NOT_FOUND",
            message="Class code not found. Check the code with your teacher.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    student_id = int(user.user_id)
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

    try:
        add_student_to_class(db, student_id=student_id, class_id=classroom.id)
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="ALREADY_ENROLLED",
            message="You are already enrolled in this class.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc

    return ClassroomItem(
        id=classroom.public_id or str(classroom.id),
        name=classroom.name,
        code=None,
    )


@router.post("/assignments/draft", response_model=AssignmentItem)
async def save_assignment_draft(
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

    teacher_id = int(user.user_id)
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
        assignment = create_assignment(
            db,
            teacher_id=teacher_id,
            class_id=classroom.id,
            title=payload.title,
        )
        assignment.public_id = payload.id
        assignment.version = 1
        db.commit()
        db.refresh(assignment)
        for prompt in payload.questions:
            add_question(
                db,
                teacher_id=teacher_id,
                assignment_id=assignment.id,
                prompt=prompt,
                answer_key="",
            )
        return _assignment_to_item(db, assignment, class_ref)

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
    db.commit()
    for prompt in payload.questions:
        add_question(
            db,
            teacher_id=teacher_id,
            assignment_id=existing.id,
            prompt=prompt,
            answer_key="",
        )
    db.refresh(existing)
    return _assignment_to_item(db, existing, class_ref)


@router.post("/assignments/{assignment_id}/publish", response_model=AssignmentItem)
async def publish_assignment_route(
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
    teacher_id = int(user.user_id)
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

    published = publish_assignment(
        db, teacher_id=teacher_id, assignment_id=assignment.id
    )
    published.version += 1
    db.commit()
    db.refresh(published)
    class_ref = classroom.public_id or str(classroom.id)
    return _assignment_to_item(db, published, class_ref)
