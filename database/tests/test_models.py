
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from database.models import (
    Assignment,
    Attempt,
    Base,
    Class,
    Membership,
    Question,
    StepCheck,
    User,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)

    TestSession = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    session = TestSession()

    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def create_test_user(db_session, email, role):
    user = User(
        email=email,
        password_hash="test-password-hash",
        role=role,
    )
    db_session.add(user)
    db_session.commit()
    return user


def create_assignment_context(db_session):
    teacher = create_test_user(db_session, "teacher@test.com", "teacher")
    student = create_test_user(db_session, "student@test.com", "student")

    classroom = Class(
        teacher_id=teacher.id,
        name="Algebra",
        join_code="ALGEBRA123",
    )
    db_session.add(classroom)
    db_session.commit()

    assignment = Assignment(
        class_id=classroom.id,
        title="Linear Equations",
    )
    db_session.add(assignment)
    db_session.commit()

    question = Question(
        assignment_id=assignment.id,
        prompt="Solve 2x + 3 = 11",
        answer_key="x = 4",
    )
    db_session.add(question)
    db_session.commit()

    return teacher, student, classroom, assignment, question


def test_valid_teacher_and_student_can_be_created(db_session):
    teacher = create_test_user(db_session, "teacher@test.com", "teacher")
    student = create_test_user(db_session, "student@test.com", "student")

    assert teacher.id is not None
    assert student.id is not None


def test_invalid_user_role_is_rejected(db_session):
    user = User(
        email="invalid@test.com",
        password_hash="test-hash",
        role="admin",
    )
    db_session.add(user)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_duplicate_class_membership_is_rejected(db_session):
    _, student, classroom, _, _ = create_assignment_context(db_session)

    db_session.add(
        Membership(class_id=classroom.id, student_id=student.id)
    )
    db_session.commit()

    db_session.add(
        Membership(class_id=classroom.id, student_id=student.id)
    )

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_assignment_attempt_requires_assignment_context(db_session):
    _, student, _, assignment, question = create_assignment_context(db_session)

    attempt = Attempt(
        student_id=student.id,
        mode="assignment",
        assignment_id=assignment.id,
        question_id=question.id,
        status="draft",
    )
    db_session.add(attempt)
    db_session.commit()

    assert attempt.id is not None


def test_private_attempt_stores_problem_text(db_session):
    _, student, _, _, _ = create_assignment_context(db_session)

    attempt = Attempt(
        student_id=student.id,
        mode="private",
        problem_text="Solve x + 5 = 12",
        status="draft",
    )
    db_session.add(attempt)
    db_session.commit()

    assert attempt.id is not None
    assert attempt.problem_text == "Solve x + 5 = 12"
    assert attempt.assignment_id is None
    assert attempt.question_id is None


def test_private_attempt_without_problem_text_is_rejected(db_session):
    _, student, _, _, _ = create_assignment_context(db_session)

    attempt = Attempt(
        student_id=student.id,
        mode="private",
        status="draft",
    )
    db_session.add(attempt)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_draft_attempt_cannot_have_submission_timestamp(db_session):
    from database.models import utc_now

    _, student, _, _, _ = create_assignment_context(db_session)

    attempt = Attempt(
        student_id=student.id,
        mode="private",
        problem_text="Solve x + 5 = 12",
        status="draft",
        submitted_at=utc_now(),
    )
    db_session.add(attempt)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_step_check_requires_positive_step_number(db_session):
    _, student, _, _, _ = create_assignment_context(db_session)

    attempt = Attempt(
        student_id=student.id,
        mode="private",
        problem_text="Solve x + 5 = 12",
    )
    db_session.add(attempt)
    db_session.commit()

    check = StepCheck(
        attempt_id=attempt.id,
        request_id="00000000-0000-4000-8000-000000000001",
        step_number=0,
        submitted_step="x = 12 - 5",
        is_correct=True,
    )
    db_session.add(check)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_same_request_id_cannot_be_saved_twice_for_one_attempt(db_session):
    _, student, _, _, _ = create_assignment_context(db_session)

    attempt = Attempt(
        student_id=student.id,
        mode="private",
        problem_text="Solve x + 5 = 12",
    )
    db_session.add(attempt)
    db_session.commit()

    request_id = "00000000-0000-4000-8000-000000000002"

    first_check = StepCheck(
        attempt_id=attempt.id,
        request_id=request_id,
        step_number=1,
        submitted_step="x = 12 - 5",
        is_correct=True,
    )
    db_session.add(first_check)
    db_session.commit()

    duplicate_check = StepCheck(
        attempt_id=attempt.id,
        request_id=request_id,
        step_number=1,
        submitted_step="x = 12 - 5",
        is_correct=True,
    )
    db_session.add(duplicate_check)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_different_request_ids_can_check_same_step(db_session):
    _, student, _, _, _ = create_assignment_context(db_session)

    attempt = Attempt(
        student_id=student.id,
        mode="private",
        problem_text="Solve x + 5 = 12",
    )
    db_session.add(attempt)
    db_session.commit()

    first_check = StepCheck(
        attempt_id=attempt.id,
        request_id="00000000-0000-4000-8000-000000000003",
        step_number=1,
        submitted_step="x = 12 - 5",
        is_correct=False,
    )

    second_check = StepCheck(
        attempt_id=attempt.id,
        request_id="00000000-0000-4000-8000-000000000004",
        step_number=1,
        submitted_step="x = 7",
        is_correct=True,
    )

    db_session.add_all([first_check, second_check])
    db_session.commit()

    assert len(attempt.step_checks) == 2


from database.queries import (
    add_question,
    add_student_to_class,
    create_assignment,
    create_assignment_attempt,
    create_class,
    create_private_attempt,
    create_user,
    get_assignment_misconception_summary,
    get_assignment_submitted_student_counts,
    get_attempt_for_student,
    get_class_by_join_code,
    get_class_submitted_student_count,
    get_published_assignments_for_student,
    get_step_checks_for_attempt,
    get_user_by_email,
    get_user_by_id,
    publish_assignment,
    record_step_check,
    save_attempt_draft,
    submit_attempt,
)


def test_create_user(db_session):
    user = create_user(
        db_session,
        email="RAM@EXAMPLE.COM",
        password_hash="hashed-password",
        role="student",
    )
    assert user.id is not None
    assert user.email == "ram@example.com"
    assert user.role == "student"


def test_get_user_by_id(db_session):
    user = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    result = get_user_by_id(db_session, user.id)
    assert result is not None
    assert result.email == "student@example.com"


def test_get_user_by_email_normalizes_email(db_session):
    create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    result = get_user_by_email(db_session, "  TEACHER@EXAMPLE.COM ")
    assert result is not None
    assert result.role == "teacher"


def test_get_user_by_id_returns_none_for_missing_user(db_session):
    assert get_user_by_id(db_session, 9999) is None


def test_get_user_by_email_returns_none_for_missing_user(db_session):
    assert get_user_by_email(db_session, "missing@example.com") is None


def test_create_user_rejects_duplicate_email(db_session):
    create_user(
        db_session,
        email="duplicate@example.com",
        password_hash="hash-one",
        role="student",
    )

    with pytest.raises(IntegrityError):
        create_user(
            db_session,
            email="duplicate@example.com",
            password_hash="hash-two",
            role="student",
        )


def test_create_class(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Calculus 101",
        join_code="CALC101",
    )
    assert classroom.id is not None
    assert classroom.teacher_id == teacher.id
    assert classroom.name == "Calculus 101"
    assert classroom.join_code == "CALC101"


def test_create_class_rejects_student_owner(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )

    with pytest.raises(ValueError):
        create_class(
            db_session,
            teacher_id=student.id,
            name="Unauthorized Class",
            join_code="NOPE123",
        )


def test_get_class_by_join_code(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    created = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Linear Algebra",
        join_code="LINALG1",
    )

    result = get_class_by_join_code(db_session, "LINALG1")
    assert result is not None
    assert result.id == created.id
    assert result.name == "Linear Algebra"


def test_get_class_by_join_code_returns_none_for_unknown_code(db_session):
    assert get_class_by_join_code(db_session, "UNKNOWN") is None


def test_add_student_to_class(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Geometry",
        join_code="GEOM101",
    )

    membership = add_student_to_class(
        db_session,
        student_id=student.id,
        class_id=classroom.id,
    )
    assert membership.id is not None
    assert membership.student_id == student.id
    assert membership.class_id == classroom.id


def test_add_student_to_class_rejects_teacher_member(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    other_teacher = create_user(
        db_session,
        email="other.teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Physics",
        join_code="PHYS101",
    )

    with pytest.raises(ValueError):
        add_student_to_class(
            db_session,
            student_id=other_teacher.id,
            class_id=classroom.id,
        )


def test_add_student_to_class_rejects_duplicate_membership(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Trigonometry",
        join_code="TRIG101",
    )

    add_student_to_class(
        db_session,
        student_id=student.id,
        class_id=classroom.id,
    )

    with pytest.raises(IntegrityError):
        add_student_to_class(
            db_session,
            student_id=student.id,
            class_id=classroom.id,
        )

    assert get_class_by_join_code(db_session, "TRIG101") is not None


def test_create_assignment(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Calculus",
        join_code="CALC201",
    )

    assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Derivatives",
    )
    assert assignment.id is not None
    assert assignment.class_id == classroom.id
    assert assignment.title == "Derivatives"
    assert assignment.status == "draft"
    assert assignment.published_at is None


def test_create_assignment_rejects_student_creator(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Calculus",
        join_code="CALC202",
    )

    with pytest.raises(ValueError):
        create_assignment(
            db_session,
            teacher_id=student.id,
            class_id=classroom.id,
            title="Unauthorized Assignment",
        )


def test_create_assignment_rejects_non_owning_teacher(db_session):
    owner = create_user(
        db_session,
        email="owner@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    other_teacher = create_user(
        db_session,
        email="other@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=owner.id,
        name="Calculus",
        join_code="CALC203",
    )

    with pytest.raises(ValueError):
        create_assignment(
            db_session,
            teacher_id=other_teacher.id,
            class_id=classroom.id,
            title="Wrong Owner Assignment",
        )


def test_add_question(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Algebra",
        join_code="ALG201",
    )
    assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Quadratics",
    )

    question = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment.id,
        prompt="Solve x^2 - 9 = 0",
        answer_key="x = 3 or x = -3",
    )
    assert question.id is not None
    assert question.assignment_id == assignment.id
    assert question.prompt == "Solve x^2 - 9 = 0"
    assert question.answer_key == "x = 3 or x = -3"


def test_add_question_rejects_non_owning_teacher(db_session):
    owner = create_user(
        db_session,
        email="owner@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    other_teacher = create_user(
        db_session,
        email="other@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=owner.id,
        name="Algebra",
        join_code="ALG202",
    )
    assignment = create_assignment(
        db_session,
        teacher_id=owner.id,
        class_id=classroom.id,
        title="Quadratics",
    )

    with pytest.raises(ValueError):
        add_question(
            db_session,
            teacher_id=other_teacher.id,
            assignment_id=assignment.id,
            prompt="Solve x^2 = 4",
            answer_key="x = 2 or x = -2",
        )


def test_publish_assignment(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Geometry",
        join_code="GEO201",
    )
    assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Triangles",
    )

    published = publish_assignment(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment.id,
    )
    assert published.status == "published"
    assert published.published_at is not None


def test_publish_assignment_rejects_non_owning_teacher(db_session):
    owner = create_user(
        db_session,
        email="owner@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    other_teacher = create_user(
        db_session,
        email="other@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=owner.id,
        name="Geometry",
        join_code="GEO202",
    )
    assignment = create_assignment(
        db_session,
        teacher_id=owner.id,
        class_id=classroom.id,
        title="Triangles",
    )

    with pytest.raises(ValueError):
        publish_assignment(
            db_session,
            teacher_id=other_teacher.id,
            assignment_id=assignment.id,
        )


def test_publish_assignment_rejects_invalid_state_transition(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Geometry",
        join_code="GEO203",
    )
    assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Triangles",
    )

    publish_assignment(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment.id,
    )

    with pytest.raises(ValueError):
        publish_assignment(
            db_session,
            teacher_id=teacher.id,
            assignment_id=assignment.id,
        )


def test_get_published_assignments_for_student_returns_only_published_without_answer_keys(
    db_session,
):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Calculus",
        join_code="CALC301",
    )
    add_student_to_class(
        db_session,
        student_id=student.id,
        class_id=classroom.id,
    )

    published_assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Published Set",
    )
    add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=published_assignment.id,
        prompt="Differentiate x^2",
        answer_key="2x",
    )
    publish_assignment(
        db_session,
        teacher_id=teacher.id,
        assignment_id=published_assignment.id,
    )

    draft_assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Draft Set",
    )
    add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=draft_assignment.id,
        prompt="Differentiate x^3",
        answer_key="3x^2",
    )

    results = get_published_assignments_for_student(
        db_session,
        student_id=student.id,
        class_id=classroom.id,
    )
    assert len(results) == 1
    assert results[0]["id"] == published_assignment.id
    assert results[0]["title"] == "Published Set"
    assert results[0]["status"] == "published"
    assert len(results[0]["questions"]) == 1
    assert results[0]["questions"][0]["prompt"] == "Differentiate x^2"
    assert "answer_key" not in results[0]["questions"][0]


def test_get_published_assignments_for_student_rejects_non_member(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Calculus",
        join_code="CALC302",
    )

    with pytest.raises(ValueError):
        get_published_assignments_for_student(
            db_session,
            student_id=student.id,
            class_id=classroom.id,
        )


def test_get_published_assignments_for_student_rejects_teacher(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Calculus",
        join_code="CALC303",
    )

    with pytest.raises(ValueError):
        get_published_assignments_for_student(
            db_session,
            student_id=teacher.id,
            class_id=classroom.id,
        )


def _setup_published_assignment_with_student(db_session):
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Calculus",
        join_code="CALC401",
    )
    add_student_to_class(
        db_session,
        student_id=student.id,
        class_id=classroom.id,
    )
    assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Limits",
    )
    question = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment.id,
        prompt="Find lim x->2 of x^2",
        answer_key="4",
    )
    publish_assignment(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment.id,
    )
    return teacher, student, classroom, assignment, question


def test_create_assignment_attempt(db_session):
    _, student, _, assignment, question = _setup_published_assignment_with_student(
        db_session
    )

    attempt = create_assignment_attempt(
        db_session,
        student_id=student.id,
        assignment_id=assignment.id,
        question_id=question.id,
    )
    assert attempt.id is not None
    assert attempt.student_id == student.id
    assert attempt.mode == "assignment"
    assert attempt.assignment_id == assignment.id
    assert attempt.question_id == question.id
    assert attempt.status == "draft"
    assert attempt.submitted_at is None


def test_create_assignment_attempt_rejects_invalid_context(db_session):
    teacher, student, classroom, assignment, question = (
        _setup_published_assignment_with_student(db_session)
    )
    outsider = create_user(
        db_session,
        email="outsider@example.com",
        password_hash="hashed-password",
        role="student",
    )

    draft_assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Draft Assignment",
    )
    draft_question = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=draft_assignment.id,
        prompt="Solve x = 1",
        answer_key="1",
    )

    with pytest.raises(ValueError):
        create_assignment_attempt(
            db_session,
            student_id=student.id,
            assignment_id=draft_assignment.id,
            question_id=draft_question.id,
        )

    with pytest.raises(ValueError):
        create_assignment_attempt(
            db_session,
            student_id=outsider.id,
            assignment_id=assignment.id,
            question_id=question.id,
        )

    other_assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Other Published",
    )
    other_question = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=other_assignment.id,
        prompt="Solve 3x = 9",
        answer_key="3",
    )
    publish_assignment(
        db_session,
        teacher_id=teacher.id,
        assignment_id=other_assignment.id,
    )

    with pytest.raises(ValueError):
        create_assignment_attempt(
            db_session,
            student_id=student.id,
            assignment_id=assignment.id,
            question_id=other_question.id,
        )


def test_create_private_attempt(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )

    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 5x - 10 = 0",
    )
    assert attempt.id is not None
    assert attempt.student_id == student.id
    assert attempt.mode == "private"
    assert attempt.assignment_id is None
    assert attempt.question_id is None
    assert attempt.problem_text == "Solve 5x - 10 = 0"
    assert attempt.status == "draft"
    assert attempt.submitted_at is None


def test_get_attempt_for_student_rejects_cross_user_access(db_session):
    owner = create_user(
        db_session,
        email="owner@example.com",
        password_hash="hashed-password",
        role="student",
    )
    other_student = create_user(
        db_session,
        email="other@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=owner.id,
        problem_text="Solve x + 2 = 5",
    )

    assert get_attempt_for_student(db_session, attempt.id, owner.id) is not None
    assert get_attempt_for_student(db_session, attempt.id, other_student.id) is None
    assert get_attempt_for_student(db_session, 99999, owner.id) is None


def test_save_attempt_draft_preserves_draft_status_and_rejects_negative_hints(
    db_session,
):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    saved = save_attempt_draft(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        confirmed_working="2x = 8",
        hint_progress=1,
    )
    assert saved.confirmed_working == "2x = 8"
    assert saved.hint_progress == 1
    assert saved.status == "draft"
    assert saved.submitted_at is None

    with pytest.raises(ValueError):
        save_attempt_draft(
            db_session,
            attempt_id=attempt.id,
            student_id=student.id,
            confirmed_working="2x = 8",
            hint_progress=-1,
        )


def test_save_attempt_draft_rejected_after_submission(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )
    submit_attempt(db_session, attempt_id=attempt.id, student_id=student.id)

    with pytest.raises(ValueError):
        save_attempt_draft(
            db_session,
            attempt_id=attempt.id,
            student_id=student.id,
            confirmed_working="x = 4",
            hint_progress=2,
        )


def test_submit_attempt_and_reject_repeated_submission(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    submitted = submit_attempt(db_session, attempt_id=attempt.id, student_id=student.id)
    assert submitted.status == "submitted"
    assert submitted.submitted_at is not None

    with pytest.raises(ValueError):
        submit_attempt(db_session, attempt_id=attempt.id, student_id=student.id)


def test_record_and_get_step_checks(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    check = record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-1",
        step_number=1,
        submitted_step="2x = 14",
        is_correct=False,
        misconception_category="SIGN_ERROR",
        hint="What should you subtract from both sides?",
    )
    assert check.id is not None
    assert check.attempt_id == attempt.id
    assert check.is_correct is False
    assert check.misconception_category == "SIGN_ERROR"

    checks = get_step_checks_for_attempt(db_session, attempt.id, student.id)
    assert len(checks) == 1
    assert checks[0].id == check.id


def test_step_check_rejects_cross_user_access(db_session):
    owner = create_user(
        db_session,
        email="owner@example.com",
        password_hash="hashed-password",
        role="student",
    )
    other_student = create_user(
        db_session,
        email="other@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=owner.id,
        problem_text="Solve 2x + 3 = 11",
    )
    record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=owner.id,
        request_id="req-owner",
        step_number=1,
        submitted_step="2x = 8",
        is_correct=True,
    )

    with pytest.raises(ValueError):
        record_step_check(
            db_session,
            attempt_id=attempt.id,
            student_id=other_student.id,
            request_id="req-other",
            step_number=2,
            submitted_step="x = 4",
            is_correct=True,
        )

    with pytest.raises(ValueError):
        get_step_checks_for_attempt(db_session, attempt.id, other_student.id)


def test_record_step_check_rejected_after_submission(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )
    submit_attempt(db_session, attempt_id=attempt.id, student_id=student.id)

    with pytest.raises(ValueError):
        record_step_check(
            db_session,
            attempt_id=attempt.id,
            student_id=student.id,
            request_id="req-after-submit",
            step_number=1,
            submitted_step="2x = 8",
            is_correct=True,
        )


def test_record_step_check_idempotent_duplicate_request(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    first = record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-idem",
        step_number=1,
        submitted_step="2x = 8",
        is_correct=True,
    )
    second = record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-idem",
        step_number=1,
        submitted_step="2x = 8",
        is_correct=True,
    )

    assert second.id == first.id
    checks = get_step_checks_for_attempt(db_session, attempt.id, student.id)
    assert len(checks) == 1


def test_record_step_check_rejects_reused_request_id_with_different_payload(
    db_session,
):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-conflict",
        step_number=1,
        submitted_step="2x = 14",
        is_correct=False,
    )

    with pytest.raises(ValueError):
        record_step_check(
            db_session,
            attempt_id=attempt.id,
            student_id=student.id,
            request_id="req-conflict",
            step_number=1,
            submitted_step="2x = 8",
            is_correct=True,
        )


def test_record_multiple_distinct_checks_on_same_step(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    first = record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-step1-a",
        step_number=1,
        submitted_step="2x = 14",
        is_correct=False,
        misconception_category="SIGN_ERROR",
        hint="Subtract 3 from both sides.",
    )
    second = record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-step1-b",
        step_number=1,
        submitted_step="2x = 8",
        is_correct=True,
    )

    checks = get_step_checks_for_attempt(db_session, attempt.id, student.id)
    assert [c.id for c in checks] == [first.id, second.id]


def test_record_step_check_rejects_non_positive_step_number(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    for invalid_step in (0, -1):
        with pytest.raises(ValueError):
            record_step_check(
                db_session,
                attempt_id=attempt.id,
                student_id=student.id,
                request_id=f"req-invalid-{invalid_step}",
                step_number=invalid_step,
                submitted_step="2x = 8",
                is_correct=True,
            )


def test_record_step_check_rejects_blank_request_id(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    for blank_id in ("", "   "):
        with pytest.raises(ValueError):
            record_step_check(
                db_session,
                attempt_id=attempt.id,
                student_id=student.id,
                request_id=blank_id,
                step_number=1,
                submitted_step="2x = 8",
                is_correct=True,
            )


def test_create_private_attempt_rejects_blank_problem_text_and_teacher(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    teacher = create_user(
        db_session,
        email="teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )

    for blank_text in ("", "   "):
        with pytest.raises(ValueError):
            create_private_attempt(
                db_session,
                student_id=student.id,
                problem_text=blank_text,
            )

    with pytest.raises(ValueError):
        create_private_attempt(
            db_session,
            student_id=teacher.id,
            problem_text="Solve 2x + 3 = 11",
        )


def test_save_and_submit_attempt_reject_cross_user_access(db_session):
    owner = create_user(
        db_session,
        email="owner@example.com",
        password_hash="hashed-password",
        role="student",
    )
    other_student = create_user(
        db_session,
        email="other@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=owner.id,
        problem_text="Solve 2x + 3 = 11",
    )

    with pytest.raises(ValueError):
        save_attempt_draft(
            db_session,
            attempt_id=attempt.id,
            student_id=other_student.id,
            confirmed_working="tampered",
            hint_progress=1,
        )

    with pytest.raises(ValueError):
        submit_attempt(
            db_session,
            attempt_id=attempt.id,
            student_id=other_student.id,
        )

    unchanged = get_attempt_for_student(db_session, attempt.id, owner.id)
    assert unchanged is not None
    assert unchanged.status == "draft"
    assert unchanged.confirmed_working == ""
    assert unchanged.submitted_at is None


def test_get_step_checks_for_attempt_orders_across_step_numbers(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )

    step2_first = record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-s2-1",
        step_number=2,
        submitted_step="x = 7",
        is_correct=False,
    )
    step1 = record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-s1-1",
        step_number=1,
        submitted_step="2x = 8",
        is_correct=True,
    )
    step2_second = record_step_check(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        request_id="req-s2-2",
        step_number=2,
        submitted_step="x = 4",
        is_correct=True,
    )

    checks = get_step_checks_for_attempt(db_session, attempt.id, student.id)
    assert [c.id for c in checks] == [step1.id, step2_first.id, step2_second.id]


def test_session_remains_usable_after_failed_conditional_updates(db_session):
    student = create_user(
        db_session,
        email="student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    attempt = create_private_attempt(
        db_session,
        student_id=student.id,
        problem_text="Solve 2x + 3 = 11",
    )
    save_attempt_draft(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
        confirmed_working="2x = 8",
        hint_progress=1,
    )
    submitted = submit_attempt(
        db_session,
        attempt_id=attempt.id,
        student_id=student.id,
    )
    original_submitted_at = submitted.submitted_at

    with pytest.raises(ValueError):
        submit_attempt(db_session, attempt_id=attempt.id, student_id=student.id)

    with pytest.raises(ValueError):
        save_attempt_draft(
            db_session,
            attempt_id=attempt.id,
            student_id=student.id,
            confirmed_working="overwrite attempt",
            hint_progress=2,
        )

    reloaded = get_attempt_for_student(db_session, attempt.id, student.id)
    assert reloaded is not None
    assert reloaded.status == "submitted"
    assert reloaded.confirmed_working == "2x = 8"
    assert reloaded.submitted_at == original_submitted_at


def test_concurrent_submit_and_autosave_with_two_sessions(tmp_path):
    db_file = tmp_path / "concurrent.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as setup_session:
        student = create_user(
            setup_session,
            email="concurrent@example.com",
            password_hash="hashed-password",
            role="student",
        )
        attempt = create_private_attempt(
            setup_session,
            student_id=student.id,
            problem_text="Solve 2x + 3 = 11",
        )
        student_id = student.id
        attempt_id = attempt.id

    barrier = threading.Barrier(2)

    def attempt_submit():
        with SessionLocal() as session:
            barrier.wait()
            return submit_attempt(session, attempt_id=attempt_id, student_id=student_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(attempt_submit), executor.submit(attempt_submit)]
        successes = []
        failures = []
        for future in futures:
            try:
                successes.append(future.result())
            except ValueError as exc:
                failures.append(exc)

    assert len(successes) == 1
    assert len(failures) == 1
    winning_submitted_at = successes[0].submitted_at

    with SessionLocal() as verify_session:
        with pytest.raises(ValueError):
            save_attempt_draft(
                verify_session,
                attempt_id=attempt_id,
                student_id=student_id,
                confirmed_working="late autosave",
                hint_progress=3,
            )

        persisted = get_attempt_for_student(verify_session, attempt_id, student_id)
        assert persisted is not None
        assert persisted.status == "submitted"
        assert persisted.submitted_at == winning_submitted_at
        assert persisted.confirmed_working == ""

    engine.dispose()


def test_record_step_check_rejects_stale_cached_attempt_after_other_session_submits(
    tmp_path,
):
    db_file = tmp_path / "stale_cache.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as setup_session:
        student = create_user(
            setup_session,
            email="stale@example.com",
            password_hash="hashed-password",
            role="student",
        )
        attempt = create_private_attempt(
            setup_session,
            student_id=student.id,
            problem_text="Solve 2x + 3 = 11",
        )
        student_id = student.id
        attempt_id = attempt.id

    with SessionLocal() as session_a, SessionLocal() as session_b:
        cached_attempt = get_attempt_for_student(session_a, attempt_id, student_id)
        assert cached_attempt is not None
        assert cached_attempt.status == "draft"
        session_a.commit()

        submit_attempt(session_b, attempt_id=attempt_id, student_id=student_id)
        assert cached_attempt.status == "draft"

        with pytest.raises(ValueError):
            record_step_check(
                session_a,
                attempt_id=attempt_id,
                student_id=student_id,
                request_id="req-stale",
                step_number=1,
                submitted_step="2x = 8",
                is_correct=True,
            )

        assert session_a.query(StepCheck).filter_by(attempt_id=attempt_id).count() == 0

    engine.dispose()


def test_concurrent_submit_versus_record_step_check_with_two_sessions(tmp_path):
    db_file = tmp_path / "submit_vs_check.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as setup_session:
        student = create_user(
            setup_session,
            email="race@example.com",
            password_hash="hashed-password",
            role="student",
        )
        attempt = create_private_attempt(
            setup_session,
            student_id=student.id,
            problem_text="Solve 2x + 3 = 11",
        )
        student_id = student.id
        attempt_id = attempt.id

    barrier = threading.Barrier(2)

    def run_submit():
        with SessionLocal() as session:
            barrier.wait()
            return submit_attempt(session, attempt_id=attempt_id, student_id=student_id)

    def run_step_check():
        with SessionLocal() as session:
            barrier.wait()
            return record_step_check(
                session,
                attempt_id=attempt_id,
                student_id=student_id,
                request_id="req-concurrent-check",
                step_number=1,
                submitted_step="2x = 8",
                is_correct=True,
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        submit_future = executor.submit(run_submit)
        check_future = executor.submit(run_step_check)

        submitted = submit_future.result()
        assert submitted.status == "submitted"

        check_rejected = False
        try:
            check_future.result()
        except ValueError:
            check_rejected = True

    with SessionLocal() as verify_session:
        persisted_checks = (
            verify_session.query(StepCheck).filter_by(attempt_id=attempt_id).all()
        )
        if check_rejected:
            assert len(persisted_checks) == 0
        else:
            assert len(persisted_checks) == 1

    engine.dispose()


def test_concurrent_record_step_check_identical_payloads_with_two_sessions(tmp_path):
    db_file = tmp_path / "step_check_idem.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as setup_session:
        student = create_user(
            setup_session,
            email="idem-concurrent@example.com",
            password_hash="hashed-password",
            role="student",
        )
        attempt = create_private_attempt(
            setup_session,
            student_id=student.id,
            problem_text="Solve 2x + 3 = 11",
        )
        student_id = student.id
        attempt_id = attempt.id

    barrier = threading.Barrier(2)

    def run_check():
        with SessionLocal() as session:
            barrier.wait()
            check = record_step_check(
                session,
                attempt_id=attempt_id,
                student_id=student_id,
                request_id="req-same-concurrent",
                step_number=1,
                submitted_step="2x = 8",
                is_correct=True,
            )
            return check.id

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(run_check)
        second_future = executor.submit(run_check)
        first_check_id = first_future.result()
        second_check_id = second_future.result()

    assert first_check_id == second_check_id

    with SessionLocal() as verify_session:
        rows = (
            verify_session.query(StepCheck)
            .filter_by(attempt_id=attempt_id, request_id="req-same-concurrent")
            .all()
        )
        assert len(rows) == 1
        assert rows[0].id == first_check_id

    engine.dispose()


def test_concurrent_record_step_check_conflicting_payloads_with_two_sessions(tmp_path):
    db_file = tmp_path / "step_check_conflict.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as setup_session:
        student = create_user(
            setup_session,
            email="conflict-concurrent@example.com",
            password_hash="hashed-password",
            role="student",
        )
        attempt = create_private_attempt(
            setup_session,
            student_id=student.id,
            problem_text="Solve 2x + 3 = 11",
        )
        student_id = student.id
        attempt_id = attempt.id

    barrier = threading.Barrier(2)

    def run_check(submitted_step, is_correct):
        with SessionLocal() as session:
            barrier.wait()
            return record_step_check(
                session,
                attempt_id=attempt_id,
                student_id=student_id,
                request_id="req-conflict-concurrent",
                step_number=1,
                submitted_step=submitted_step,
                is_correct=is_correct,
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(run_check, "2x = 8", True),
            executor.submit(run_check, "2x = 14", False),
        ]
        successes = []
        failures = []
        for future in futures:
            try:
                successes.append(future.result())
            except ValueError as exc:
                failures.append(exc)

    assert len(successes) == 1
    assert len(failures) == 1

    with SessionLocal() as verify_session:
        rows = (
            verify_session.query(StepCheck)
            .filter_by(attempt_id=attempt_id, request_id="req-conflict-concurrent")
            .all()
        )
        assert len(rows) == 1
        assert rows[0].id == successes[0].id
        assert rows[0].submitted_step == successes[0].submitted_step

    engine.dispose()


def test_record_step_check_integrity_error_recovery_with_two_sessions(
    tmp_path,
    monkeypatch,
):
    db_file = tmp_path / "step_check_ie_recovery.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as setup_session:
        student = create_user(
            setup_session,
            email="ie-recovery@example.com",
            password_hash="hashed-password",
            role="student",
        )
        attempt = create_private_attempt(
            setup_session,
            student_id=student.id,
            problem_text="Solve 2x + 3 = 11",
        )
        student_id = student.id
        attempt_id = attempt.id

    with SessionLocal() as session_b:
        original = record_step_check(
            session_b,
            attempt_id=attempt_id,
            student_id=student_id,
            request_id="req-ie-recovery",
            step_number=1,
            submitted_step="2x = 8",
            is_correct=True,
        )
        original_id = original.id

    with SessionLocal() as session_a:
        real_scalar = session_a.scalar
        bypass_state = {"skip_next_step_check": True}

        def scalar_bypassing_precheck(statement, *args, **kwargs):
            result = real_scalar(statement, *args, **kwargs)
            if isinstance(result, StepCheck) and bypass_state["skip_next_step_check"]:
                bypass_state["skip_next_step_check"] = False
                return None
            return result

        monkeypatch.setattr(session_a, "scalar", scalar_bypassing_precheck)

        recovered = record_step_check(
            session_a,
            attempt_id=attempt_id,
            student_id=student_id,
            request_id="req-ie-recovery",
            step_number=1,
            submitted_step="2x = 8",
            is_correct=True,
        )
        assert recovered.id == original_id

        bypass_state["skip_next_step_check"] = True
        with pytest.raises(ValueError):
            record_step_check(
                session_a,
                attempt_id=attempt_id,
                student_id=student_id,
                request_id="req-ie-recovery",
                step_number=1,
                submitted_step="2x = 14",
                is_correct=False,
            )

        rows = (
            session_a.query(StepCheck)
            .filter_by(attempt_id=attempt_id, request_id="req-ie-recovery")
            .all()
        )
        assert len(rows) == 1
        assert rows[0].id == original_id

    engine.dispose()


def test_class_and_assignment_submitted_student_counts(db_session):
    teacher = create_user(
        db_session,
        email="analytics-teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student_one = create_user(
        db_session,
        email="s1@example.com",
        password_hash="hashed-password",
        role="student",
    )
    student_two = create_user(
        db_session,
        email="s2@example.com",
        password_hash="hashed-password",
        role="student",
    )
    student_three = create_user(
        db_session,
        email="s3@example.com",
        password_hash="hashed-password",
        role="student",
    )

    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Analytics Class",
        join_code="ANLYT101",
    )
    for student in (student_one, student_two, student_three):
        add_student_to_class(db_session, student_id=student.id, class_id=classroom.id)

    assignment_one = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Assignment One",
    )
    q1 = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment_one.id,
        prompt="Solve x + 1 = 2",
        answer_key="x = 1",
    )
    q2 = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment_one.id,
        prompt="Solve x + 2 = 4",
        answer_key="x = 2",
    )
    publish_assignment(db_session, teacher_id=teacher.id, assignment_id=assignment_one.id)

    assignment_two = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Assignment Two",
    )
    q3 = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment_two.id,
        prompt="Solve 2x = 6",
        answer_key="x = 3",
    )
    publish_assignment(db_session, teacher_id=teacher.id, assignment_id=assignment_two.id)

    # Student 1 submits two attempts in Assignment One and one in Assignment Two
    s1_a1_q1 = create_assignment_attempt(db_session, student_one.id, assignment_one.id, q1.id)
    submit_attempt(db_session, s1_a1_q1.id, student_one.id)
    s1_a1_q2 = create_assignment_attempt(db_session, student_one.id, assignment_one.id, q2.id)
    submit_attempt(db_session, s1_a1_q2.id, student_one.id)
    s1_a2_q3 = create_assignment_attempt(db_session, student_one.id, assignment_two.id, q3.id)
    submit_attempt(db_session, s1_a2_q3.id, student_one.id)

    # Student 2 only has a draft attempt (must not count)
    create_assignment_attempt(db_session, student_two.id, assignment_one.id, q1.id)

    # Student 3 only has a submitted private attempt (must not count)
    s3_private = create_private_attempt(db_session, student_three.id, "Solve 9x = 18")
    submit_attempt(db_session, s3_private.id, student_three.id)

    assert get_class_submitted_student_count(db_session, teacher.id, classroom.id) == 1

    per_assignment = get_assignment_submitted_student_counts(
        db_session, teacher.id, classroom.id
    )
    assert per_assignment == [
        {
            "assignment_id": assignment_one.id,
            "title": "Assignment One",
            "status": "published",
            "distinct_student_count": 1,
        },
        {
            "assignment_id": assignment_two.id,
            "title": "Assignment Two",
            "status": "published",
            "distinct_student_count": 1,
        },
    ]


def test_analytics_rejects_unauthorized_users_and_other_teachers(db_session):
    owner = create_user(
        db_session,
        email="owner-analytics@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    other_teacher = create_user(
        db_session,
        email="other-analytics@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="student-analytics@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=owner.id,
        name="Owner Class",
        join_code="OWN101",
    )
    assignment = create_assignment(
        db_session,
        teacher_id=owner.id,
        class_id=classroom.id,
        title="Owner Assignment",
    )

    for unauthorized_id in (other_teacher.id, student.id):
        with pytest.raises(ValueError):
            get_class_submitted_student_count(
                db_session, unauthorized_id, classroom.id
            )
        with pytest.raises(ValueError):
            get_assignment_submitted_student_counts(
                db_session, unauthorized_id, classroom.id
            )
        with pytest.raises(ValueError):
            get_assignment_misconception_summary(
                db_session,
                unauthorized_id,
                assignment.id,
                minimum_group_size=1,
            )


def test_misconception_aggregation_and_small_group_suppression(db_session):
    teacher = create_user(
        db_session,
        email="misc-teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    s1 = create_user(db_session, "ms1@example.com", "hashed-password", "student")
    s2 = create_user(db_session, "ms2@example.com", "hashed-password", "student")
    s3 = create_user(db_session, "ms3@example.com", "hashed-password", "student")

    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Misconception Class",
        join_code="MISC101",
    )
    for student in (s1, s2, s3):
        add_student_to_class(db_session, student.id, classroom.id)

    assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Linear Equations",
    )
    question = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment.id,
        prompt="Solve 2x + 3 = 11",
        answer_key="x = 4",
    )
    publish_assignment(db_session, teacher.id, assignment.id)

    # Student 1: multiple SIGN_ERROR checks on a submitted attempt (counts as 1 student)
    a1 = create_assignment_attempt(db_session, s1.id, assignment.id, question.id)
    record_step_check(
        db_session, a1.id, s1.id, "r1", 1, "2x = 14", False, "SIGN_ERROR"
    )
    record_step_check(
        db_session, a1.id, s1.id, "r2", 2, "x = 7", False, "SIGN_ERROR"
    )
    record_step_check(
        db_session, a1.id, s1.id, "r3", 3, "x = 4", True, None
    )
    submit_attempt(db_session, a1.id, s1.id)

    # Student 2: SIGN_ERROR (total 2 distinct students) and ARITHMETIC_ERROR (total 1 student)
    a2 = create_assignment_attempt(db_session, s2.id, assignment.id, question.id)
    record_step_check(
        db_session, a2.id, s2.id, "r4", 1, "2x = 14", False, "SIGN_ERROR"
    )
    record_step_check(
        db_session, a2.id, s2.id, "r5", 2, "x = 5", False, "ARITHMETIC_ERROR"
    )
    submit_attempt(db_session, a2.id, s2.id)

    # Student 3: draft attempt + submitted private attempt (neither may count)
    a3_draft = create_assignment_attempt(db_session, s3.id, assignment.id, question.id)
    record_step_check(
        db_session, a3_draft.id, s3.id, "r6", 1, "2x = 14", False, "ARITHMETIC_ERROR"
    )
    a3_private = create_private_attempt(db_session, s3.id, "Solve 3x = 9")
    record_step_check(
        db_session, a3_private.id, s3.id, "r7", 1, "x = 2", False, "ARITHMETIC_ERROR"
    )
    submit_attempt(db_session, a3_private.id, s3.id)

    # With minimum_group_size=2, ARITHMETIC_ERROR (1 student) is suppressed
    summary_min_2 = get_assignment_misconception_summary(
        db_session, teacher.id, assignment.id, minimum_group_size=2
    )
    assert summary_min_2 == [
        {"misconception_category": "SIGN_ERROR", "affected_student_count": 2}
    ]
    assert all("student" not in key for row in summary_min_2 for key in row if key != "affected_student_count")

    # With minimum_group_size=1, both categories are returned
    summary_min_1 = get_assignment_misconception_summary(
        db_session, teacher.id, assignment.id, minimum_group_size=1
    )
    assert summary_min_1 == [
        {"misconception_category": "SIGN_ERROR", "affected_student_count": 2},
        {"misconception_category": "ARITHMETIC_ERROR", "affected_student_count": 1},
    ]


def test_misconception_aggregation_rejects_invalid_thresholds(db_session):
    teacher = create_user(
        db_session,
        email="thresh-teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Threshold Class",
        join_code="THRESH1",
    )
    assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Threshold Assignment",
    )

    for invalid_threshold in (0, -1, False, "2"):
        with pytest.raises(ValueError):
            get_assignment_misconception_summary(
                db_session,
                teacher.id,
                assignment.id,
                minimum_group_size=invalid_threshold,  # type: ignore[arg-type]
            )


def test_analytics_counts_completed_attempts_and_zero_submission_and_draft_assignments(
    db_session,
):
    teacher = create_user(
        db_session,
        email="completed-teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="completed-student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Completed Class",
        join_code="COMP101",
    )
    add_student_to_class(db_session, student.id, classroom.id)

    completed_assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Completed Assignment",
    )
    question = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=completed_assignment.id,
        prompt="Solve 4x = 12",
        answer_key="x = 3",
    )
    publish_assignment(db_session, teacher.id, completed_assignment.id)

    zero_submission_assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Zero Submissions",
    )
    publish_assignment(db_session, teacher.id, zero_submission_assignment.id)

    draft_assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Draft Assignment",
    )

    attempt = create_assignment_attempt(
        db_session, student.id, completed_assignment.id, question.id
    )
    submit_attempt(db_session, attempt.id, student.id)
    attempt.status = "completed"
    db_session.commit()

    assert get_class_submitted_student_count(db_session, teacher.id, classroom.id) == 1
    assert get_assignment_submitted_student_counts(
        db_session, teacher.id, classroom.id
    ) == [
        {
            "assignment_id": completed_assignment.id,
            "title": "Completed Assignment",
            "status": "published",
            "distinct_student_count": 1,
        },
        {
            "assignment_id": zero_submission_assignment.id,
            "title": "Zero Submissions",
            "status": "published",
            "distinct_student_count": 0,
        },
        {
            "assignment_id": draft_assignment.id,
            "title": "Draft Assignment",
            "status": "draft",
            "distinct_student_count": 0,
        },
    ]


def test_misconception_aggregation_excludes_empty_string_category(db_session):
    teacher = create_user(
        db_session,
        email="empty-cat-teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )
    student = create_user(
        db_session,
        email="empty-cat-student@example.com",
        password_hash="hashed-password",
        role="student",
    )
    classroom = create_class(
        db_session,
        teacher_id=teacher.id,
        name="Empty Category Class",
        join_code="EMPCAT1",
    )
    add_student_to_class(db_session, student.id, classroom.id)
    assignment = create_assignment(
        db_session,
        teacher_id=teacher.id,
        class_id=classroom.id,
        title="Empty Category Assignment",
    )
    question = add_question(
        db_session,
        teacher_id=teacher.id,
        assignment_id=assignment.id,
        prompt="Solve x = 1",
        answer_key="x = 1",
    )
    publish_assignment(db_session, teacher.id, assignment.id)

    attempt = create_assignment_attempt(
        db_session, student.id, assignment.id, question.id
    )
    record_step_check(
        db_session, attempt.id, student.id, "req-empty-cat", 1, "x = 2", False, ""
    )
    record_step_check(
        db_session, attempt.id, student.id, "req-null-cat", 2, "x = 1", True, None
    )
    record_step_check(
        db_session,
        attempt.id,
        student.id,
        "req-valid-cat",
        3,
        "x = -1",
        False,
        "SIGN_ERROR",
    )
    submit_attempt(db_session, attempt.id, student.id)

    summary = get_assignment_misconception_summary(
        db_session, teacher.id, assignment.id, minimum_group_size=1
    )
    assert summary == [
        {"misconception_category": "SIGN_ERROR", "affected_student_count": 1}
    ]


def test_analytics_rejects_nonexistent_class_and_assignment(db_session):
    teacher = create_user(
        db_session,
        email="missing-target-teacher@example.com",
        password_hash="hashed-password",
        role="teacher",
    )

    with pytest.raises(ValueError):
        get_class_submitted_student_count(db_session, teacher.id, 99999)

    with pytest.raises(ValueError):
        get_assignment_misconception_summary(
            db_session, teacher.id, 99999, minimum_group_size=1
        )
