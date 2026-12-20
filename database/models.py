
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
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
