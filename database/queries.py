from datetime import datetime
from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.models import (
    Assignment,
    Attempt,
    Class,
    Membership,
    Question,
    Session as UserSession,
    StepCheck,
    User,
    utc_now,
)


def _commit_and_refresh(db: Session, instance):
    """Commit the current transaction and refresh the given model instance."""
    try:
        db.commit()
        db.refresh(instance)
        return instance
    except IntegrityError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def get_user_by_id(db: Session, user_id: int) -> User | None:
    """Return a user by ID."""
    return db.get(User, user_id)


def get_user_by_email(db: Session, email: str) -> User | None:
    """Return a user by email address."""
    statement = select(User).where(User.email == email.strip().lower())
    return db.scalar(statement)


def create_user(
    db: Session,
    email: str,
    password_hash: str,
    role: str,
    name: str = "",
    language: str | None = None,
) -> User:
    """Create and return a user.

    Password hashing must happen before calling this function.
    """
    resolved_name = name.strip() if name and name.strip() else email.strip().split("@")[0]
    user = User(
        email=email.strip().lower(),
        password_hash=password_hash,
        role=role,
        name=resolved_name,
        language=language,
    )

    db.add(user)
    return _commit_and_refresh(db, user)


def create_class(
    db: Session,
    teacher_id: int,
    name: str,
    join_code: str,
    *,
    max_students: int = 100,
    enrollment_open: bool = True,
    request_id: str | None = None,
) -> Class:
    """Create and return a class owned by a teacher."""
    teacher = db.get(User, teacher_id)
    if teacher is None:
        raise ValueError(f"Teacher with id {teacher_id} does not exist.")
    if teacher.role != "teacher":
        raise ValueError("Only users with role 'teacher' can create a class.")
    if max_students not in (100, 200, 300, 400, 500, 600, 700, 800, 900, 1000):
        raise ValueError("max_students must be a multiple of 100 between 100 and 1000.")

    classroom = Class(
        teacher_id=teacher_id,
        name=name,
        join_code=join_code.strip().upper(),
        max_students=max_students,
        enrollment_open=enrollment_open,
        request_id=request_id.strip() if request_id else None,
    )

    db.add(classroom)
    return _commit_and_refresh(db, classroom)


def get_class_by_join_code(
    db: Session, join_code: str, *, for_update: bool = False
) -> Class | None:
    """Return a class by its join code (trimmed and case-insensitive)."""
    cleaned = join_code.strip().upper()
    if not cleaned:
        return None
    statement = select(Class).where(func.upper(func.trim(Class.join_code)) == cleaned)
    if for_update and db.bind is not None and db.bind.dialect.name != "sqlite":
        statement = statement.with_for_update()
    return db.scalar(statement)


def add_student_to_class(
    db: Session,
    student_id: int,
    class_id: int,
) -> Membership:
    """Add a student to a class atomically enforcing enrollment status and capacity."""
    student = db.get(User, student_id)
    if student is None:
        raise ValueError(f"Student with id {student_id} does not exist.")
    if student.role != "student":
        raise ValueError("Only users with role 'student' can be added to a class.")

    if db.bind is not None and db.bind.dialect.name == "sqlite" and not db.in_transaction():
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")

    stmt = select(Class).where(Class.id == class_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update()
    classroom = db.scalar(stmt)
    if classroom is None:
        raise ValueError(f"Class with id {class_id} does not exist.")
    if not classroom.enrollment_open:
        raise ValueError("Enrollment for this class is currently paused.")

    current_count = int(
        db.scalar(
            select(func.count(Membership.id)).where(Membership.class_id == class_id)
        )
        or 0
    )
    if current_count >= classroom.max_students:
        raise ValueError("Classroom has reached maximum student capacity.")

    membership = Membership(
        class_id=class_id,
        student_id=student_id,
    )

    db.add(membership)
    return _commit_and_refresh(db, membership)


def create_assignment(
    db: Session,
    teacher_id: int,
    class_id: int,
    title: str,
) -> Assignment:
    """Create and return a draft assignment owned by the class teacher."""
    teacher = db.get(User, teacher_id)
    if teacher is None:
        raise ValueError(f"Teacher with id {teacher_id} does not exist.")
    if teacher.role != "teacher":
        raise ValueError("Only users with role 'teacher' can create an assignment.")

    classroom = db.get(Class, class_id)
    if classroom is None:
        raise ValueError(f"Class with id {class_id} does not exist.")
    if classroom.teacher_id != teacher_id:
        raise ValueError("Only the teacher who owns the class can create an assignment.")

    assignment = Assignment(
        class_id=class_id,
        title=title,
        status="draft",
    )

    db.add(assignment)
    return _commit_and_refresh(db, assignment)


def add_question(
    db: Session,
    teacher_id: int,
    assignment_id: int,
    prompt: str,
    answer_key: str,
) -> Question:
    """Create and return a question for an assignment owned by the teacher."""
    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise ValueError(f"Assignment with id {assignment_id} does not exist.")

    classroom = db.get(Class, assignment.class_id)
    if classroom is None or classroom.teacher_id != teacher_id:
        raise ValueError("Only the teacher who owns the class can add a question.")

    question = Question(
        assignment_id=assignment_id,
        prompt=prompt,
        answer_key=answer_key,
    )

    db.add(question)
    return _commit_and_refresh(db, question)


def publish_assignment(
    db: Session,
    teacher_id: int,
    assignment_id: int,
) -> Assignment:
    """Publish a draft assignment owned by the teacher."""
    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise ValueError(f"Assignment with id {assignment_id} does not exist.")

    classroom = db.get(Class, assignment.class_id)
    if classroom is None or classroom.teacher_id != teacher_id:
        raise ValueError("Only the teacher who owns the class can publish an assignment.")

    if assignment.status != "draft":
        raise ValueError("Only draft assignments can be published.")

    assignment.status = "published"
    assignment.published_at = utc_now()

    return _commit_and_refresh(db, assignment)


def get_published_assignments_for_student(
    db: Session,
    student_id: int,
    class_id: int,
) -> list[dict]:
    """Return published assignments for a student in a class without answer keys."""
    student = db.get(User, student_id)
    if student is None:
        raise ValueError(f"Student with id {student_id} does not exist.")
    if student.role != "student":
        raise ValueError("Only users with role 'student' can retrieve student assignments.")

    classroom = db.get(Class, class_id)
    if classroom is None:
        raise ValueError(f"Class with id {class_id} does not exist.")

    membership = db.scalar(
        select(Membership).where(
            Membership.class_id == class_id,
            Membership.student_id == student_id,
        )
    )
    if membership is None:
        raise ValueError("Student is not a member of the specified class.")

    assignments = db.scalars(
        select(Assignment)
        .where(
            Assignment.class_id == class_id,
            Assignment.status == "published",
        )
        .order_by(Assignment.id)
    ).all()

    if not assignments:
        return []

    assignment_ids = [a.id for a in assignments]
    question_rows = db.execute(
        select(Question.assignment_id, Question.id, Question.prompt)
        .where(Question.assignment_id.in_(assignment_ids))
        .order_by(Question.id)
    ).all()
    questions_by_assignment: dict[int, list[dict]] = {aid: [] for aid in assignment_ids}
    for row in question_rows:
        questions_by_assignment[int(row.assignment_id)].append(
            {"id": row.id, "prompt": row.prompt}
        )

    return [
        {
            "id": assignment.id,
            "class_id": assignment.class_id,
            "title": assignment.title,
            "status": assignment.status,
            "created_at": assignment.created_at,
            "published_at": assignment.published_at,
            "questions": questions_by_assignment.get(assignment.id, []),
        }
        for assignment in assignments
    ]


def _require_student(db: Session, student_id: int) -> User:
    """Return the user if it exists and has the student role."""
    student = db.get(User, student_id)
    if student is None:
        raise ValueError(f"Student with id {student_id} does not exist.")
    if student.role != "student":
        raise ValueError("Only users with role 'student' can perform this operation.")
    return student


def create_assignment_attempt(
    db: Session,
    student_id: int,
    assignment_id: int,
    question_id: int,
) -> Attempt:
    """Create and return a draft assignment-mode attempt for a student."""
    _require_student(db, student_id)

    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise ValueError(f"Assignment with id {assignment_id} does not exist.")
    if assignment.status != "published":
        raise ValueError("Attempts can only be created for published assignments.")

    membership = db.scalar(
        select(Membership).where(
            Membership.class_id == assignment.class_id,
            Membership.student_id == student_id,
        )
    )
    if membership is None:
        raise ValueError("Student is not a member of the assignment's class.")

    question = db.get(Question, question_id)
    if question is None or question.assignment_id != assignment_id:
        raise ValueError("Question does not belong to the specified assignment.")

    attempt = Attempt(
        student_id=student_id,
        mode="assignment",
        assignment_id=assignment_id,
        question_id=question_id,
        problem_text=None,
        status="draft",
        confirmed_working="",
        hint_progress=0,
        submitted_at=None,
    )

    db.add(attempt)
    return _commit_and_refresh(db, attempt)


def create_private_attempt(
    db: Session,
    student_id: int,
    problem_text: str,
) -> Attempt:
    """Create and return a draft private-mode attempt for a student."""
    _require_student(db, student_id)
    if not problem_text or not problem_text.strip():
        raise ValueError("Problem text must not be empty.")

    attempt = Attempt(
        student_id=student_id,
        mode="private",
        assignment_id=None,
        question_id=None,
        problem_text=problem_text,
        status="draft",
        confirmed_working="",
        hint_progress=0,
        submitted_at=None,
    )

    db.add(attempt)
    return _commit_and_refresh(db, attempt)


def get_attempt_for_student(
    db: Session,
    attempt_id: int,
    student_id: int,
) -> Attempt | None:
    """Return an attempt only if it belongs to the specified student."""
    statement = select(Attempt).where(
        Attempt.id == attempt_id,
        Attempt.student_id == student_id,
    )
    return db.scalar(statement)


def save_attempt_draft(
    db: Session,
    attempt_id: int,
    student_id: int,
    confirmed_working: str,
    hint_progress: int,
) -> Attempt:
    """Update working and hint progress on a student's draft attempt."""
    if hint_progress < 0:
        raise ValueError("Hint progress cannot be negative.")

    statement = (
        update(Attempt)
        .where(
            Attempt.id == attempt_id,
            Attempt.student_id == student_id,
            Attempt.status == "draft",
        )
        .values(
            confirmed_working=confirmed_working,
            hint_progress=hint_progress,
            updated_at=utc_now(),
        )
    )

    try:
        result = db.execute(statement)
        if result.rowcount != 1:
            db.rollback()
            raise ValueError("Attempt not found, not owned by student, or not a draft.")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    attempt = get_attempt_for_student(db, attempt_id, student_id)
    if attempt is None:
        raise ValueError("Attempt not found or not owned by student.")
    db.refresh(attempt)
    return attempt


def submit_attempt(
    db: Session,
    attempt_id: int,
    student_id: int,
) -> Attempt:
    """Submit a student's draft attempt atomically."""
    now = utc_now()
    statement = (
        update(Attempt)
        .where(
            Attempt.id == attempt_id,
            Attempt.student_id == student_id,
            Attempt.status == "draft",
        )
        .values(
            status="submitted",
            submitted_at=now,
            updated_at=now,
        )
    )

    try:
        result = db.execute(statement)
        if result.rowcount != 1:
            db.rollback()
            raise ValueError(
                "Attempt not found, not owned by student, or already submitted."
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    attempt = get_attempt_for_student(db, attempt_id, student_id)
    if attempt is None:
        raise ValueError("Attempt not found or not owned by student.")
    db.refresh(attempt)
    return attempt


def _step_check_payload_matches(
    existing: StepCheck,
    step_number: int,
    submitted_step: str,
    is_correct: bool,
    misconception_category: str | None,
    hint: str | None,
) -> bool:
    """Return True if an existing StepCheck matches the incoming check payload."""
    return (
        existing.step_number == step_number
        and existing.submitted_step == submitted_step
        and existing.is_correct == is_correct
        and existing.misconception_category == misconception_category
        and existing.hint == hint
    )


def record_step_check(
    db: Session,
    attempt_id: int,
    student_id: int,
    request_id: str,
    step_number: int,
    submitted_step: str,
    is_correct: bool,
    misconception_category: str | None = None,
    hint: str | None = None,
) -> StepCheck:
    """Persist a step check for a draft attempt with request-ID idempotency."""
    if not request_id or not request_id.strip():
        raise ValueError("Request ID must not be empty.")
    if step_number <= 0:
        raise ValueError("Step number must be positive.")

    attempt = db.scalar(
        select(Attempt)
        .where(
            Attempt.id == attempt_id,
            Attempt.student_id == student_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if attempt is None:
        raise ValueError("Attempt not found or not owned by student.")
    if attempt.status != "draft":
        raise ValueError("Step checks can only be recorded on draft attempts.")

    # SQLite ignores FOR UPDATE and uses deferred read locks on SELECT.
    # Acquire a write lock and re-verify draft status before checking/inserting
    # so a concurrent submit_attempt() cannot commit in between.
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        lock_result = db.execute(
            update(Attempt)
            .where(
                Attempt.id == attempt_id,
                Attempt.student_id == student_id,
                Attempt.status == "draft",
            )
            .values(status=Attempt.status)
        )
        if lock_result.rowcount != 1:
            db.rollback()
            raise ValueError("Step checks can only be recorded on draft attempts.")

    existing = db.scalar(
        select(StepCheck).where(
            StepCheck.attempt_id == attempt_id,
            StepCheck.request_id == request_id,
        )
    )
    if existing is not None:
        if _step_check_payload_matches(
            existing,
            step_number,
            submitted_step,
            is_correct,
            misconception_category,
            hint,
        ):
            db.rollback()
            db.refresh(existing)
            return existing
        db.rollback()
        raise ValueError("Request ID already used for this attempt with a different payload.")

    step_check = StepCheck(
        attempt_id=attempt_id,
        request_id=request_id,
        step_number=step_number,
        submitted_step=submitted_step,
        is_correct=is_correct,
        misconception_category=misconception_category,
        hint=hint,
    )

    try:
        db.add(step_check)
        db.commit()
        db.refresh(step_check)
        return step_check
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(StepCheck).where(
                StepCheck.attempt_id == attempt_id,
                StepCheck.request_id == request_id,
            )
        )
        if existing is not None:
            if _step_check_payload_matches(
                existing,
                step_number,
                submitted_step,
                is_correct,
                misconception_category,
                hint,
            ):
                db.refresh(existing)
                return existing
            raise ValueError(
                "Request ID already used for this attempt with a different payload."
            )
        raise
    except Exception:
        db.rollback()
        raise


def get_step_checks_for_attempt(
    db: Session,
    attempt_id: int,
    student_id: int,
) -> list[StepCheck]:
    """Return step checks for a student's attempt ordered by step number and time."""
    attempt = get_attempt_for_student(db, attempt_id, student_id)
    if attempt is None:
        raise ValueError("Attempt not found or not owned by student.")

    statement = (
        select(StepCheck)
        .where(StepCheck.attempt_id == attempt_id)
        .order_by(
            StepCheck.step_number.asc(),
            StepCheck.checked_at.asc(),
            StepCheck.id.asc(),
        )
    )
    return list(db.scalars(statement).all())


def _require_teacher_owns_class(
    db: Session,
    teacher_id: int,
    class_id: int,
) -> Class:
    """Verify the user is a teacher and owns the specified class."""
    teacher = db.get(User, teacher_id)
    if teacher is None:
        raise ValueError(f"Teacher with id {teacher_id} does not exist.")
    if teacher.role != "teacher":
        raise ValueError("Only users with role 'teacher' can access class analytics.")

    classroom = db.get(Class, class_id)
    if classroom is None:
        raise ValueError(f"Class with id {class_id} does not exist.")
    if classroom.teacher_id != teacher_id:
        raise ValueError("Only the teacher who owns the class can access its analytics.")
    return classroom


def get_class_submitted_student_count(
    db: Session,
    teacher_id: int,
    class_id: int,
) -> int:
    """Return the count of distinct students with submitted/completed assignment attempts in a class."""
    _require_teacher_owns_class(db, teacher_id, class_id)

    count = db.scalar(
        select(func.count(func.distinct(Attempt.student_id)))
        .select_from(Attempt)
        .join(Assignment, Attempt.assignment_id == Assignment.id)
        .where(
            Assignment.class_id == class_id,
            Attempt.mode == "assignment",
            Attempt.status.in_(("submitted", "completed")),
        )
    )
    return int(count or 0)


def get_assignment_submitted_student_counts(
    db: Session,
    teacher_id: int,
    class_id: int,
) -> list[dict]:
    """Return distinct student counts for all assignments in the authorized class.

    Includes both draft and published assignments; each count includes only
    distinct students with submitted or completed assignment attempts.
    """
    _require_teacher_owns_class(db, teacher_id, class_id)

    rows = db.execute(
        select(
            Assignment.id.label("assignment_id"),
            Assignment.title.label("title"),
            Assignment.status.label("status"),
            func.count(func.distinct(Attempt.student_id)).label(
                "distinct_student_count"
            ),
        )
        .outerjoin(
            Attempt,
            and_(
                Attempt.assignment_id == Assignment.id,
                Attempt.mode == "assignment",
                Attempt.status.in_(("submitted", "completed")),
            ),
        )
        .where(Assignment.class_id == class_id)
        .group_by(Assignment.id, Assignment.title, Assignment.status)
        .order_by(Assignment.id.asc())
    ).all()

    return [
        {
            "assignment_id": row.assignment_id,
            "title": row.title,
            "status": row.status,
            "distinct_student_count": int(row.distinct_student_count or 0),
        }
        for row in rows
    ]


def get_assignment_misconception_summary(
    db: Session,
    teacher_id: int,
    assignment_id: int,
    minimum_group_size: int,
) -> list[dict]:
    """Aggregate misconception categories by distinct affected students with small-group suppression."""
    if (
        not isinstance(minimum_group_size, int)
        or isinstance(minimum_group_size, bool)
        or minimum_group_size <= 0
    ):
        raise ValueError("minimum_group_size must be a positive integer.")

    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise ValueError(f"Assignment with id {assignment_id} does not exist.")

    _require_teacher_owns_class(db, teacher_id, assignment.class_id)

    distinct_students = func.count(func.distinct(Attempt.student_id)).label(
        "affected_student_count"
    )
    rows = db.execute(
        select(
            StepCheck.misconception_category.label("misconception_category"),
            distinct_students,
        )
        .select_from(StepCheck)
        .join(Attempt, StepCheck.attempt_id == Attempt.id)
        .where(
            Attempt.assignment_id == assignment_id,
            Attempt.mode == "assignment",
            Attempt.status.in_(("submitted", "completed")),
            StepCheck.misconception_category.is_not(None),
            StepCheck.misconception_category != "",
        )
        .group_by(StepCheck.misconception_category)
        .having(distinct_students >= minimum_group_size)
        .order_by(
            distinct_students.desc(),
            StepCheck.misconception_category.asc(),
        )
    ).all()

    return [
        {
            "misconception_category": row.misconception_category,
            "affected_student_count": int(row.affected_student_count),
        }
        for row in rows
    ]


def create_session(
    db: Session,
    user_id: int,
    token_hash: str,
    expires_at: datetime,
) -> UserSession:
    """Persist an authenticated session token hash."""
    session_row = UserSession(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    db.add(session_row)
    return _commit_and_refresh(db, session_row)


def get_session_with_user(
    db: Session,
    token_hash: str,
) -> tuple[UserSession, User] | None:
    """Return active (non-expired) session and its user for token_hash."""
    row = db.execute(
        select(UserSession, User)
        .join(User, UserSession.user_id == User.id)
        .where(UserSession.token_hash == token_hash)
    ).first()
    if row is None:
        return None
    session_row, user = row
    expires_at = session_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=utc_now().tzinfo)
    if expires_at <= utc_now():
        db.execute(delete(UserSession).where(UserSession.id == session_row.id))
        db.commit()
        return None
    return session_row, user


def delete_session(db: Session, token_hash: str) -> None:
    """Delete a session by token hash."""
    db.execute(delete(UserSession).where(UserSession.token_hash == token_hash))
    db.commit()


def update_user_language(db: Session, user_id: int, language: str) -> User:
    """Update preferred language ('en' or 'hi') for a user."""
    user = db.get(User, user_id)
    if user is None:
        raise ValueError(f"User with id {user_id} does not exist.")
    user.language = language
    return _commit_and_refresh(db, user)


def get_class_misconception_counts_raw(
    db: Session,
    teacher_id: int,
    class_id: int,
    assignment_id: int | None = None,
) -> dict[str, int]:
    """Return raw distinct-student misconception counts for class attempts (excluding private)."""
    _require_teacher_owns_class(db, teacher_id, class_id)

    distinct_students = func.count(func.distinct(Attempt.student_id)).label(
        "affected_student_count"
    )
    filters = [
        Assignment.class_id == class_id,
        Attempt.mode == "assignment",
        StepCheck.misconception_category.is_not(None),
        StepCheck.misconception_category != "",
    ]
    if assignment_id is not None:
        filters.append(Attempt.assignment_id == assignment_id)

    rows = db.execute(
        select(
            StepCheck.misconception_category.label("misconception_category"),
            distinct_students,
        )
        .select_from(StepCheck)
        .join(Attempt, StepCheck.attempt_id == Attempt.id)
        .join(Assignment, Attempt.assignment_id == Assignment.id)
        .where(*filters)
        .group_by(StepCheck.misconception_category)
        .order_by(StepCheck.misconception_category.asc())
    ).all()

    return {
        row.misconception_category: int(row.affected_student_count)
        for row in rows
    }
