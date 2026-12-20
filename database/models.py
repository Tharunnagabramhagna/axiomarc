
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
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
    email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    two_step_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    theme: Mapped[str] = mapped_column(
        String(16), nullable=False, default="system", server_default="system"
    )
    reduced_motion: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    avatar_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    teaching_mode: Mapped[str] = mapped_column(
        String(24), nullable=False, default="socratic", server_default="socratic"
    )
    personalization_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    classes: Mapped[list["Class"]] = relationship(back_populates="teacher")
    memberships: Mapped[list["Membership"]] = relationship(back_populates="student")
    attempts: Mapped[list["Attempt"]] = relationship(back_populates="student")
    sessions: Mapped[list["Session"]] = relationship(back_populates="user")
    avatar: Mapped["UserAvatar | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    oauth_identities: Mapped[list["UserOAuthIdentity"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("role IN ('teacher', 'student')", name="ck_users_role"),
        CheckConstraint(
            "language IS NULL OR language IN ('en', 'hi')",
            name="ck_users_language",
        ),
        CheckConstraint(
            "theme IN ('system', 'light', 'dark')",
            name="ck_users_theme",
        ),
        CheckConstraint(
            "teaching_mode IN ('beginner', 'socratic', 'exam_prep', 'revision', 'deep_learning', 'challenge', 'teacher')",
            name="ck_users_teaching_mode",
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
    reauthenticated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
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


class UserAvatar(Base):
    __tablename__ = "user_avatars"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    content_type: Mapped[str] = mapped_column(String(64))
    image_data: Mapped[bytes] = mapped_column(LargeBinary)
    sha256: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="avatar")


class UserOAuthIdentity(Base):
    __tablename__ = "user_oauth_identities"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32))
    provider_subject: Mapped[str] = mapped_column(String(255))
    provider_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="oauth_identities")

    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_oauth_provider_subject",
        ),
        UniqueConstraint(
            "user_id",
            "provider",
            name="uq_oauth_user_provider",
        ),
        CheckConstraint(
            "provider IN ('google', 'facebook')",
            name="ck_oauth_provider",
        ),
    )


class AuthChallenge(Base):
    __tablename__ = "auth_challenges"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    purpose: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    secret_hash: Mapped[str] = mapped_column(String(255))
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default="5"
    )
    resend_available_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default="private", server_default="private"
    )
    attempt_public_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    problem_text: Mapped[str] = mapped_column(Text, default="")
    topic: Mapped[str | None] = mapped_column(String(80), nullable=True)
    title: Mapped[str] = mapped_column(String(200), default="New tutoring chat")
    language: Mapped[str] = mapped_column(
        String(10), nullable=False, default="en", server_default="en"
    )
    folder: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", server_default=""
    )
    is_pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    owner: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "mode IN ('private', 'assignment')", name="ck_conversations_mode"
        ),
        CheckConstraint(
            "language IN ('en', 'hi')", name="ck_conversations_language"
        ),
        Index("ix_conversations_owner_updated", "owner_id", "updated_at"),
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    intent: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content: Mapped[str] = mapped_column(Text)
    structured_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")

    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant')", name="ck_conv_messages_role"
        ),
        Index(
            "ix_conv_messages_conv_created",
            "conversation_id",
            "created_at",
            "id",
        ),
    )


class LearningEvent(Base):
    """Immutable validated learning event driving Mistake DNA, Knowledge Atlas, and Adaptive Intelligence."""

    __tablename__ = "learning_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    attempt_public_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    conversation_public_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    context_mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default="private", server_default="private"
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    topic_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    concept_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(
        String(16), nullable=False, default="standard", server_default="standard"
    )
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    is_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    first_wrong_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mistake_category: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    hint_used: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    hint_level: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    is_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    provenance: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="verification_unavailable",
        server_default="verification_unavailable",
    )
    problem_signature: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", server_default=""
    )
    metadata_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="{}", server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )

    __table_args__ = (
        CheckConstraint(
            "context_mode IN ('private', 'assignment')",
            name="ck_learning_events_context_mode",
        ),
        CheckConstraint(
            "difficulty IN ('foundational', 'standard', 'challenge')",
            name="ck_learning_events_difficulty",
        ),
        CheckConstraint(
            "hint_level >= 0",
            name="ck_learning_events_hint_level",
        ),
        Index("ix_learning_events_user_created", "user_id", "created_at"),
        Index(
            "ix_learning_events_user_concept",
            "user_id",
            "concept_id",
            "created_at",
        ),
        Index(
            "ix_learning_events_user_mistake",
            "user_id",
            "mistake_category",
            "created_at",
        ),
    )


class ConceptMastery(Base):
    """Incremental concept mastery state derived solely from verified learning events."""

    __tablename__ = "concept_mastery"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    concept_id: Mapped[str] = mapped_column(String(64), nullable=False)
    taxonomy_version: Mapped[str] = mapped_column(
        String(16), nullable=False, default="v1.0", server_default="v1.0"
    )
    state: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="not_assessed",
        server_default="not_assessed",
    )
    mastery_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    distinct_problems: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    correct_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    incorrect_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    hint_assisted_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    recent_streak: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    recurring_mistakes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_difficulty: Mapped[str] = mapped_column(
        String(16), nullable=False, default="standard", server_default="standard"
    )
    last_event_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "concept_id",
            name="uq_concept_mastery_user_concept",
        ),
        CheckConstraint(
            "state IN ('not_assessed', 'learning', 'developing', 'proficient', 'strong_evidence')",
            name="ck_concept_mastery_state",
        ),
        CheckConstraint(
            "mastery_score IS NULL OR (mastery_score >= 0.0 AND mastery_score <= 1.0)",
            name="ck_concept_mastery_score_bounds",
        ),
    )


class MistakeDNARecord(Base):
    """Incremental Mistake DNA summary per (user, mistake_category) with clean-streak tracking."""

    __tablename__ = "mistake_dna_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    mistake_category: Mapped[str] = mapped_column(String(64), nullable=False)
    occurrence_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    affected_problems: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_topic_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_concept_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    consecutive_clean_after: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="observed_once",
        server_default="observed_once",
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "mistake_category",
            name="uq_mistake_dna_user_category",
        ),
        CheckConstraint(
            "status IN ('observed_once', 'recurring', 'improving', 'resolved')",
            name="ck_mistake_dna_status",
        ),
    )


# ---------------------------------------------------------------------------
# Phase 2 — Education & Examination Intelligence Shared Schema
# ---------------------------------------------------------------------------


class QuestionItem(Base):
    """Versioned Question Vault item shared by Exam Studio, Adaptive Assignments, and Smart Marking."""

    __tablename__ = "question_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    subject: Mapped[str] = mapped_column(String(32), nullable=False, default="maths", server_default="maths")
    grade_level: Mapped[str] = mapped_column(String(32), nullable=False, default="Class 10", server_default="Class 10")
    topic_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    concept_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(String(24), nullable=False, default="standard", server_default="standard")
    question_type: Mapped[str] = mapped_column(String(24), nullable=False, default="equation", server_default="equation")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft", index=True)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="manual", server_default="manual")
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    expected_answer: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    accepted_answers_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    domain_note: Mapped[str] = mapped_column(String(120), nullable=False, default="real", server_default="real")
    solution_outline: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    max_marks: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("2.00"), server_default="2.00")
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_review", server_default="needs_review")
    verification_note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    parent_question_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_items.id", ondelete="SET NULL"), nullable=True
    )
    rubric_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'approved', 'archived')",
            name="ck_question_items_status",
        ),
        CheckConstraint(
            "difficulty IN ('foundational', 'standard', 'challenge')",
            name="ck_question_items_difficulty",
        ),
        CheckConstraint(
            "question_type IN ('numerical', 'algebraic', 'equation', 'mcq', 'step_based', 'conceptual')",
            name="ck_question_items_type",
        ),
        CheckConstraint(
            "verification_status IN ('verified', 'needs_review', 'rejected', 'unsupported')",
            name="ck_question_items_ver_status",
        ),
        Index("ix_question_items_owner_status_topic", "owner_id", "status", "topic_id"),
    )


class StudyPlan(Base):
    """Personalized Study Navigator plan scoped privately to one user."""

    __tablename__ = "study_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    subject: Mapped[str] = mapped_column(String(32), nullable=False, default="maths", server_default="maths")
    exam_date: Mapped[str] = mapped_column(String(10), nullable=False)
    daily_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60, server_default="60")
    session_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    preferred_days_json: Mapped[str] = mapped_column(Text, nullable=False, default="[0,1,2,3,4,5,6]", server_default="[0,1,2,3,4,5,6]")
    difficulty_pref: Mapped[str] = mapped_column(String(24), nullable=False, default="standard", server_default="standard")
    topics_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    goals_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    uses_personalization: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    summary_note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    tasks: Mapped[list["StudyTask"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'completed', 'archived')",
            name="ck_study_plans_status",
        ),
    )


class StudyTask(Base):
    """Daily deterministic Study Navigator task preserving completed history across regenerations."""

    __tablename__ = "study_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("study_plans.id", ondelete="CASCADE"), index=True)
    scheduled_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    topic_id: Mapped[str] = mapped_column(String(64), nullable=False)
    concept_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False, default="practice", server_default="practice")
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    practice_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    plan: Mapped["StudyPlan"] = relationship(back_populates="tasks")

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'completed', 'missed', 'rescheduled')",
            name="ck_study_tasks_status",
        ),
    )


class ExamDefinition(Base):
    """Exam Studio definition (private practice, timed mock, or teacher-published class assessment)."""

    __tablename__ = "exam_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subject: Mapped[str] = mapped_column(String(32), nullable=False, default="maths", server_default="maths")
    grade_level: Mapped[str] = mapped_column(String(32), nullable=False, default="Class 10", server_default="Class 10")
    topics_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    difficulty: Mapped[str] = mapped_column(String(24), nullable=False, default="standard", server_default="standard")
    mode: Mapped[str] = mapped_column(String(32), nullable=False, default="timed_mock", server_default="timed_mock")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ready", server_default="ready", index=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    total_marks: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")
    hints_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    reveal_after_submit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    questions: Mapped[list["ExamQuestionSnapshot"]] = relationship(
        back_populates="exam", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "mode IN ('practice', 'timed_mock', 'published_assessment')",
            name="ck_exam_defs_mode",
        ),
        CheckConstraint(
            "status IN ('draft', 'ready', 'published', 'archived')",
            name="ck_exam_defs_status",
        ),
    )


class ExamQuestionSnapshot(Base):
    """Immutable snapshot of a question and its rubric captured when creating/publishing an exam."""

    __tablename__ = "exam_question_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exam_definitions.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_items.id", ondelete="SET NULL"), nullable=True
    )
    question_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    question_type: Mapped[str] = mapped_column(String(24), nullable=False)
    options_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    expected_answer: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    accepted_answers_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    rubric_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    topic_id: Mapped[str] = mapped_column(String(64), nullable=False)
    concept_id: Mapped[str] = mapped_column(String(64), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(24), nullable=False, default="standard", server_default="standard")
    max_marks: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("1.00"), server_default="1.00")
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="verified", server_default="verified")

    exam: Mapped["ExamDefinition"] = relationship(back_populates="questions")


class ExamSession(Base):
    """Server-timed examination session with atomic idempotent submission."""

    __tablename__ = "exam_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exam_definitions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="in_progress", server_default="in_progress", index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submit_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    total_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")
    requires_manual_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    evaluation_summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")

    responses: Mapped[list["ExamResponse"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("exam_id", "user_id", "attempt_number", name="uq_exam_session_attempt"),
        CheckConstraint(
            "status IN ('in_progress', 'submitted', 'expired', 'evaluated', 'requires_review')",
            name="ck_exam_sessions_status",
        ),
    )


class ExamResponse(Base):
    """Student answer and Smart Marking result for one immutable exam question snapshot."""

    __tablename__ = "exam_responses"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("exam_sessions.id", ondelete="CASCADE"), index=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("exam_question_snapshots.id", ondelete="CASCADE"), index=True)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    working_lines_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    suggested_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    approved_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft")
    criterion_marks_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    feedback_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    provenance: Mapped[str] = mapped_column(String(32), nullable=False, default="needs_clarification", server_default="needs_clarification")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    session: Mapped["ExamSession"] = relationship(back_populates="responses")

    __table_args__ = (
        UniqueConstraint("session_id", "snapshot_id", name="uq_exam_response_session_snap"),
        CheckConstraint(
            "status IN ('draft', 'evaluated', 'requires_review', 'adjusted')",
            name="ck_exam_responses_status",
        ),
    )


class MarkingAdjustment(Base):
    """Auditable teacher mark adjustment record for Smart Marking."""

    __tablename__ = "marking_adjustments"

    id: Mapped[int] = mapped_column(primary_key=True)
    response_id: Mapped[int] = mapped_column(ForeignKey("exam_responses.id", ondelete="CASCADE"), index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    previous_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    adjusted_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    criterion_overrides_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AnswerSheetSubmission(Base):
    """Multi-page AnswerSheet AI evaluation submission (direct Gemini multimodal, no standalone OCR)."""

    __tablename__ = "answer_sheet_submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    exam_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_sessions.id", ondelete="SET NULL"), nullable=True
    )
    class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="Handwritten Answer Sheet", server_default="Handwritten Answer Sheet")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_review", server_default="needs_review")
    total_suggested_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    total_approved_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")
    extraction_source: Mapped[str] = mapped_column(String(32), nullable=False, default="deterministic_fallback", server_default="deterministic_fallback")
    flags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    report_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    pages: Mapped[list["AnswerSheetPage"]] = relationship(
        back_populates="submission", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'needs_review', 'evaluated', 'rejected')",
            name="ck_answer_sheet_status",
        ),
    )


class AnswerSheetPage(Base):
    """Per-page immutable extraction + separately tracked correction history."""

    __tablename__ = "answer_sheet_pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("answer_sheet_submissions.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    width_px: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    height_px: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    extracted_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    corrected_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    flags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    submission: Mapped["AnswerSheetSubmission"] = relationship(back_populates="pages")

    __table_args__ = (
        UniqueConstraint("submission_id", "page_number", name="uq_answer_sheet_page_num"),
    )


class CopilotDraft(Base):
    """Teacher Copilot editable drafts (never auto-published)."""

    __tablename__ = "copilot_drafts"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True
    )
    draft_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    topic_id: Mapped[str] = mapped_column(String(64), nullable=False, default="quadratic", server_default="quadratic")
    grade_level: Mapped[str] = mapped_column(String(32), nullable=False, default="Class 10", server_default="Class 10")
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    content_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    provenance: Mapped[str] = mapped_column(String(32), nullable=False, default="deterministic_template", server_default="deterministic_template")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'approved', 'archived')",
            name="ck_copilot_drafts_status",
        ),
    )


class AdaptiveAssignment(Base):
    """Teacher-published assignment allocating stable, fair, pool-backed variants across up to 1,000 students."""

    __tablename__ = "adaptive_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), index=True)
    assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("assignments.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    topic_id: Mapped[str] = mapped_column(String(64), nullable=False)
    learning_objective: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    difficulty_range: Mapped[str] = mapped_column(String(64), nullable=False, default="foundational..challenge", server_default="foundational..challenge")
    total_marks: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")
    question_pool_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft")
    publish_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    allocations: Mapped[list["AdaptiveVariantAllocation"]] = relationship(
        back_populates="adaptive_assignment", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name="ck_adaptive_assignments_status",
        ),
    )


class AdaptiveVariantAllocation(Base):
    """Stable per-student variant snapshot allocated deterministically on publish."""

    __tablename__ = "adaptive_variant_allocations"

    id: Mapped[int] = mapped_column(primary_key=True)
    adaptive_assignment_id: Mapped[int] = mapped_column(
        ForeignKey("adaptive_assignments.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    variant_tier: Mapped[str] = mapped_column(String(24), nullable=False, default="baseline", server_default="baseline")
    question_snapshots_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    allocation_reason: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="assigned", server_default="assigned")
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    adaptive_assignment: Mapped["AdaptiveAssignment"] = relationship(back_populates="allocations")

    __table_args__ = (
        UniqueConstraint(
            "adaptive_assignment_id",
            "student_id",
            name="uq_adaptive_alloc_assignment_student",
        ),
        CheckConstraint(
            "variant_tier IN ('baseline', 'reinforcement', 'standard', 'stretch')",
            name="ck_adaptive_alloc_tier",
        ),
    )


# ---------------------------------------------------------------------------
# Phase 3 — Flagship Premium Product Experience Models
# ---------------------------------------------------------------------------


class NotebookEntry(Base):
    """ArcNotes private notebook entry owned strictly by one user."""

    __tablename__ = "notebook_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    notebook_name: Mapped[str] = mapped_column(String(80), nullable=False, default="General", server_default="General")
    topic_id: Mapped[str] = mapped_column(String(64), nullable=False, default="general", server_default="general", index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    formula_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="user_note", server_default="user_note")
    source_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    provenance: Mapped[str] = mapped_column(String(32), nullable=False, default="user_authored", server_default="user_authored")
    is_bookmarked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        Index("ix_notebook_entries_user_archived", "user_id", "is_archived"),
    )


class FormulaFavorite(Base):
    """Per-user bookmarked formula from the curated AI Formula Vault."""

    __tablename__ = "formula_favorites"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    formula_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        UniqueConstraint("user_id", "formula_id", name="uq_formula_fav_user_formula"),
    )


class FocusSession(Base):
    """Focus Studio timestamp-based study timer — strictly separate from authoritative ExamSession timers."""

    __tablename__ = "focus_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False, default="Focused Study", server_default="Focused Study")
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=25, server_default="25")
    break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=5, server_default="5")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="running", server_default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'paused', 'completed', 'stopped')",
            name="ck_focus_sessions_status",
        ),
    )


class NotificationItem(Base):
    """ArcConnect idempotent in-app notifications scoped strictly to authorized recipient."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    event_key: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="general", server_default="general")
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    link_path: Mapped[str] = mapped_column(String(180), nullable=False, default="/", server_default="/")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        Index("ix_notifications_user_read_created", "user_id", "is_read", "created_at"),
    )


class NotificationPreference(Base):
    """Per-user ArcConnect notification preferences."""

    __tablename__ = "notification_preferences"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    assignments_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    exams_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    study_reminders_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    milestones_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    security_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class UserAchievement(Base):
    """ArcAchievements idempotent evidence-backed milestone awards."""

    __tablename__ = "user_achievements"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    achievement_id: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    awarded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        UniqueConstraint("user_id", "achievement_id", name="uq_user_achievement_pair"),
    )


class SharedExport(Base):
    """ArcShare explicit, revocable, expiring share record for permitted non-locked content."""

    __tablename__ = "shared_exports"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    token: Mapped[str] = mapped_column(String(96), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    export_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    provenance: Mapped[str] = mapped_column(String(32), nullable=False, default="user_authored", server_default="user_authored")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
