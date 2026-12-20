"""add learning dna events, concept mastery, mistake dna records, and user teaching preferences

Revision ID: 6e3f4a5b6c7d
Revises: 5d2e3f4a5b6c
Create Date: 2026-12-20 11:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6e3f4a5b6c7d"
down_revision: Union[str, Sequence[str], None] = "5d2e3f4a5b6c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Extend users with teaching_mode/personalization_enabled and create Learning DNA tables."""
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column(
                "teaching_mode",
                sa.String(length=24),
                nullable=False,
                server_default="socratic",
            )
        )
        batch_op.add_column(
            sa.Column(
                "personalization_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            )
        )
        batch_op.create_check_constraint(
            "ck_users_teaching_mode",
            "teaching_mode IN ('beginner', 'socratic', 'exam_prep', 'revision', 'deep_learning', 'challenge', 'teacher')",
        )

    op.create_table(
        "learning_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_key", sa.String(length=128), nullable=False, unique=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attempt_public_id", sa.String(length=64), nullable=True),
        sa.Column("conversation_public_id", sa.String(length=64), nullable=True),
        sa.Column(
            "context_mode",
            sa.String(length=20),
            nullable=False,
            server_default="private",
        ),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("topic_id", sa.String(length=64), nullable=False),
        sa.Column("concept_id", sa.String(length=64), nullable=False),
        sa.Column(
            "difficulty",
            sa.String(length=16),
            nullable=False,
            server_default="standard",
        ),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column(
            "is_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("first_wrong_line", sa.Integer(), nullable=True),
        sa.Column("mistake_category", sa.String(length=64), nullable=True),
        sa.Column(
            "hint_used",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "hint_level",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "is_completed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "provenance",
            sa.String(length=32),
            nullable=False,
            server_default="verification_unavailable",
        ),
        sa.Column(
            "problem_signature",
            sa.String(length=64),
            nullable=False,
            server_default="",
        ),
        sa.Column(
            "metadata_json",
            sa.Text(),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "context_mode IN ('private', 'assignment')",
            name="ck_learning_events_context_mode",
        ),
        sa.CheckConstraint(
            "difficulty IN ('foundational', 'standard', 'challenge')",
            name="ck_learning_events_difficulty",
        ),
        sa.CheckConstraint(
            "hint_level >= 0",
            name="ck_learning_events_hint_level",
        ),
    )
    op.create_index("ix_learning_events_event_key", "learning_events", ["event_key"], unique=True)
    op.create_index("ix_learning_events_user_id", "learning_events", ["user_id"], unique=False)
    op.create_index("ix_learning_events_attempt_public_id", "learning_events", ["attempt_public_id"], unique=False)
    op.create_index("ix_learning_events_topic_id", "learning_events", ["topic_id"], unique=False)
    op.create_index("ix_learning_events_concept_id", "learning_events", ["concept_id"], unique=False)
    op.create_index("ix_learning_events_mistake_category", "learning_events", ["mistake_category"], unique=False)
    op.create_index("ix_learning_events_created_at", "learning_events", ["created_at"], unique=False)
    op.create_index("ix_learning_events_user_created", "learning_events", ["user_id", "created_at"], unique=False)
    op.create_index("ix_learning_events_user_concept", "learning_events", ["user_id", "concept_id", "created_at"], unique=False)
    op.create_index("ix_learning_events_user_mistake", "learning_events", ["user_id", "mistake_category", "created_at"], unique=False)

    op.create_table(
        "concept_mastery",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("concept_id", sa.String(length=64), nullable=False),
        sa.Column(
            "taxonomy_version",
            sa.String(length=16),
            nullable=False,
            server_default="v1.0",
        ),
        sa.Column(
            "state",
            sa.String(length=32),
            nullable=False,
            server_default="not_assessed",
        ),
        sa.Column("mastery_score", sa.Float(), nullable=True),
        sa.Column(
            "evidence_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "distinct_problems",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "correct_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "incorrect_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "hint_assisted_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "recent_streak",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "recurring_mistakes",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "last_difficulty",
            sa.String(length=16),
            nullable=False,
            server_default="standard",
        ),
        sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id",
            "concept_id",
            name="uq_concept_mastery_user_concept",
        ),
        sa.CheckConstraint(
            "state IN ('not_assessed', 'learning', 'developing', 'proficient', 'strong_evidence')",
            name="ck_concept_mastery_state",
        ),
        sa.CheckConstraint(
            "mastery_score IS NULL OR (mastery_score >= 0.0 AND mastery_score <= 1.0)",
            name="ck_concept_mastery_score_bounds",
        ),
    )
    op.create_index("ix_concept_mastery_user_id", "concept_mastery", ["user_id"], unique=False)

    op.create_table(
        "mistake_dna_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mistake_category", sa.String(length=64), nullable=False),
        sa.Column(
            "occurrence_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "affected_problems",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("last_topic_id", sa.String(length=64), nullable=True),
        sa.Column("last_concept_id", sa.String(length=64), nullable=True),
        sa.Column(
            "consecutive_clean_after",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="observed_once",
        ),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "user_id",
            "mistake_category",
            name="uq_mistake_dna_user_category",
        ),
        sa.CheckConstraint(
            "status IN ('observed_once', 'recurring', 'improving', 'resolved')",
            name="ck_mistake_dna_status",
        ),
    )
    op.create_index("ix_mistake_dna_records_user_id", "mistake_dna_records", ["user_id"], unique=False)


def downgrade() -> None:
    """Drop Learning DNA tables and users.teaching_mode / personalization_enabled columns."""
    op.drop_index("ix_mistake_dna_records_user_id", table_name="mistake_dna_records")
    op.drop_table("mistake_dna_records")

    op.drop_index("ix_concept_mastery_user_id", table_name="concept_mastery")
    op.drop_table("concept_mastery")

    op.drop_index("ix_learning_events_user_mistake", table_name="learning_events")
    op.drop_index("ix_learning_events_user_concept", table_name="learning_events")
    op.drop_index("ix_learning_events_user_created", table_name="learning_events")
    op.drop_index("ix_learning_events_created_at", table_name="learning_events")
    op.drop_index("ix_learning_events_mistake_category", table_name="learning_events")
    op.drop_index("ix_learning_events_concept_id", table_name="learning_events")
    op.drop_index("ix_learning_events_topic_id", table_name="learning_events")
    op.drop_index("ix_learning_events_attempt_public_id", table_name="learning_events")
    op.drop_index("ix_learning_events_user_id", table_name="learning_events")
    op.drop_index("ix_learning_events_event_key", table_name="learning_events")
    op.drop_table("learning_events")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_teaching_mode", type_="check")
        batch_op.drop_column("personalization_enabled")
        batch_op.drop_column("teaching_mode")
