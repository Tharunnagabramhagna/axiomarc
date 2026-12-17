
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, validates


def utc_now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(150), default="")
    language: Mapped[str | None] = mapped_column(
        String(10), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    classes: Mapped[list["Class"]] = relationship(back_populates="teacher")
    memberships: Mapped[list["Membership"]] = relationship(back_populates="student")
    attempts: Mapped[list["Attempt"]] = relationship(back_populates="student")
    sessions: Mapped[list["Session"]] = relationship(back_populates="user")

    __table_args__ = (
        CheckConstraint("role IN ('teacher', 'student')", name="ck_users_role"),
        CheckConstraint(
            "language IS NULL OR language IN ('en', 'hi')",
            name="ck_users_language",
        ),
    )


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    token_hash: Mapped[str] = mapped_column(String(255), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="sessions")

    __table_args__ = (
        Index("ix_sessions_expires_at", "expires_at"),
    )


class Class(Base):
    __tablename__ = "classes"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True, index=True
    )
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(150))
    join_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    max_students: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default="100"
    )
    enrollment_open: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    teacher: Mapped["User"] = relationship(back_populates="classes")
    memberships: Mapped[list["Membership"]] = relationship(back_populates="classroom")
    assignments: Mapped[list["Assignment"]] = relationship(back_populates="classroom")

    @validates("join_code")
    def _canonicalize_join_code(self, _key: str, value: str) -> str:
        return value.strip().upper() if isinstance(value, str) else value

    __table_args__ = (
        CheckConstraint(
            "max_students IN (100, 200, 300, 400, 500, 600, 700, 800, 900, 1000)",
            name="ck_classes_max_students",
        ),
        UniqueConstraint(
            "teacher_id", "request_id", name="uq_classes_teacher_request"
        ),
        Index("ix_classes_teacher_id", "teacher_id"),
    )


class Membership(Base):
    __tablename__ = "memberships"

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.id", ondelete="CASCADE")
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    classroom: Mapped["Class"] = relationship(back_populates="memberships")
    student: Mapped["User"] = relationship(back_populates="memberships")

    __table_args__ = (
        UniqueConstraint("class_id", "student_id", name="uq_membership_class_student"),
        Index("ix_memberships_student_id", "student_id"),
        Index("ix_memberships_class_joined", "class_id", "joined_at", "id"),
    )


class Assignment(Base):
    __tablename__ = "assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True, index=True
    )
    class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    classroom: Mapped["Class"] = relationship(back_populates="assignments")
    questions: Mapped[list["Question"]] = relationship(back_populates="assignment")
    attempts: Mapped[list["Attempt"]] = relationship(back_populates="assignment")

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'published')",
            name="ck_assignments_status",
        ),
    )


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("assignments.id", ondelete="CASCADE")
    )
    prompt: Mapped[str] = mapped_column(Text)
    answer_key: Mapped[str] = mapped_column(Text)

    assignment: Mapped["Assignment"] = relationship(back_populates="questions")
    attempts: Mapped[list["Attempt"]] = relationship(back_populates="question")


class Attempt(Base):
    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    mode: Mapped[str] = mapped_column(String(20), index=True)

    # Assignment attempts require an assignment.
    # Private attempts do not belong to an assignment.
    assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("assignments.id", ondelete="RESTRICT"),
        nullable=True,
    )

    # Assignment attempts reference a Question.
    # Private attempts store their confirmed problem text here.
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    problem_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    public_id: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True, index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1)
    language: Mapped[str] = mapped_column(String(10), default="en")
    confirmation_status: Mapped[str] = mapped_column(
        String(32), default="awaiting_confirmation"
    )
    extracted_problem_text: Mapped[str] = mapped_column(Text, default="")
    extracted_equations_json: Mapped[str] = mapped_column(Text, default="[]")
    extracted_lines_json: Mapped[str] = mapped_column(Text, default="[]")
    confirmed_problem_text: Mapped[str] = mapped_column(Text, default="")
    confirmed_equations_json: Mapped[str] = mapped_column(Text, default="[]")
    confirmed_lines_json: Mapped[str] = mapped_column(Text, default="[]")
    last_checked_lines_json: Mapped[str] = mapped_column(Text, default="[]")
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    answer_locked: Mapped[bool] = mapped_column(Boolean, default=True)
    confirmed_working: Mapped[str] = mapped_column(Text, default="")
    hint_progress: Mapped[int] = mapped_column(Integer, default=0)
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    student: Mapped["User"] = relationship(back_populates="attempts")
    assignment: Mapped["Assignment | None"] = relationship(back_populates="attempts")
    question: Mapped["Question | None"] = relationship(back_populates="attempts")
    step_checks: Mapped[list["StepCheck"]] = relationship(
        back_populates="attempt",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "mode IN ('assignment', 'private')",
            name="ck_attempts_mode",
        ),
        CheckConstraint(
            "status IN ('draft', 'submitted', 'completed')",
            name="ck_attempts_status",
        ),
        CheckConstraint(
            "hint_progress >= 0",
            name="ck_attempts_hint_progress",
        ),
        CheckConstraint(
            """
            (
                mode = 'assignment'
                AND assignment_id IS NOT NULL
                AND question_id IS NOT NULL
                AND problem_text IS NULL
            )
            OR
            (
                mode = 'private'
                AND assignment_id IS NULL
                AND question_id IS NULL
                AND problem_text IS NOT NULL
            )
            """,
            name="ck_attempts_mode_context",
        ),
        CheckConstraint(
            """
            (status = 'draft' AND submitted_at IS NULL)
            OR
            (status IN ('submitted', 'completed') AND submitted_at IS NOT NULL)
            """,
            name="ck_attempts_submission_timestamp",
        ),
        Index("ix_attempts_student_status", "student_id", "status"),
        Index("ix_attempts_assignment_status", "assignment_id", "status"),
    )



class StepCheck(Base):
    __tablename__ = "step_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("attempts.id", ondelete="CASCADE")
    )
    request_id: Mapped[str] = mapped_column(String(36), nullable=False)
    step_number: Mapped[int] = mapped_column(Integer)
    submitted_step: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean)
    misconception_category: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    attempt: Mapped["Attempt"] = relationship(back_populates="step_checks")

    __table_args__ = (
        UniqueConstraint(
            "attempt_id",
            "request_id",
            name="uq_step_check_request",
        ),
        CheckConstraint("step_number > 0", name="ck_step_checks_step_number"),
        Index("ix_step_checks_attempt_step", "attempt_id", "step_number"),
    )
