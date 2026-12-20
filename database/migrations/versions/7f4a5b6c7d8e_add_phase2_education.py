"""add phase 2 education, examination, smart marking, answer sheet, copilot, and adaptive assignments

Revision ID: 7f4a5b6c7d8e
Revises: 6e3f4a5b6c7d
Create Date: 2026-12-20 12:58:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7f4a5b6c7d8e"
down_revision: Union[str, Sequence[str], None] = "6e3f4a5b6c7d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "question_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("class_id", sa.Integer(), sa.ForeignKey("classes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("subject", sa.String(length=32), nullable=False, server_default="maths"),
        sa.Column("grade_level", sa.String(length=32), nullable=False, server_default="Class 10"),
        sa.Column("topic_id", sa.String(length=64), nullable=False),
        sa.Column("concept_id", sa.String(length=64), nullable=False),
        sa.Column("difficulty", sa.String(length=24), nullable=False, server_default="standard"),
        sa.Column("question_type", sa.String(length=24), nullable=False, server_default="equation"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("source", sa.String(length=24), nullable=False, server_default="manual"),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("options_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("expected_answer", sa.Text(), nullable=False, server_default=""),
        sa.Column("accepted_answers_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("domain_note", sa.String(length=120), nullable=False, server_default="real"),
        sa.Column("solution_outline", sa.Text(), nullable=False, server_default=""),
        sa.Column("max_marks", sa.Numeric(6, 2), nullable=False, server_default="2.00"),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="needs_review"),
        sa.Column("verification_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_question_id", sa.Integer(), sa.ForeignKey("question_items.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rubric_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('draft', 'approved', 'archived')", name="ck_question_items_status"),
        sa.CheckConstraint("difficulty IN ('foundational', 'standard', 'challenge')", name="ck_question_items_difficulty"),
        sa.CheckConstraint(
            "question_type IN ('numerical', 'algebraic', 'equation', 'mcq', 'step_based', 'conceptual')",
            name="ck_question_items_type",
        ),
        sa.CheckConstraint(
            "verification_status IN ('verified', 'needs_review', 'rejected', 'unsupported')",
            name="ck_question_items_ver_status",
        ),
    )
    op.create_index("ix_question_items_public_id", "question_items", ["public_id"], unique=True)
    op.create_index("ix_question_items_owner_id", "question_items", ["owner_id"])
    op.create_index("ix_question_items_class_id", "question_items", ["class_id"])
    op.create_index("ix_question_items_topic_id", "question_items", ["topic_id"])
    op.create_index("ix_question_items_concept_id", "question_items", ["concept_id"])
    op.create_index("ix_question_items_status", "question_items", ["status"])
    op.create_index("ix_question_items_content_hash", "question_items", ["content_hash"])
    op.create_index("ix_question_items_owner_status_topic", "question_items", ["owner_id", "status", "topic_id"])

    op.create_table(
        "study_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("subject", sa.String(length=32), nullable=False, server_default="maths"),
        sa.Column("exam_date", sa.String(length=10), nullable=False),
        sa.Column("daily_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("session_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("preferred_days_json", sa.Text(), nullable=False, server_default="[0,1,2,3,4,5,6]"),
        sa.Column("difficulty_pref", sa.String(length=24), nullable=False, server_default="standard"),
        sa.Column("topics_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("goals_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("uses_personalization", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("summary_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'completed', 'archived')", name="ck_study_plans_status"),
    )
    op.create_index("ix_study_plans_public_id", "study_plans", ["public_id"], unique=True)
    op.create_index("ix_study_plans_user_id", "study_plans", ["user_id"])

    op.create_table(
        "study_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("study_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scheduled_date", sa.String(length=10), nullable=False),
        sa.Column("topic_id", sa.String(length=64), nullable=False),
        sa.Column("concept_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("task_type", sa.String(length=32), nullable=False, server_default="practice"),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("practice_prompt", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("order_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'missed', 'rescheduled')",
            name="ck_study_tasks_status",
        ),
    )
    op.create_index("ix_study_tasks_plan_id", "study_tasks", ["plan_id"])
    op.create_index("ix_study_tasks_scheduled_date", "study_tasks", ["scheduled_date"])

    op.create_table(
        "exam_definitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("class_id", sa.Integer(), sa.ForeignKey("classes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("subject", sa.String(length=32), nullable=False, server_default="maths"),
        sa.Column("grade_level", sa.String(length=32), nullable=False, server_default="Class 10"),
        sa.Column("topics_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("difficulty", sa.String(length=24), nullable=False, server_default="standard"),
        sa.Column("mode", sa.String(length=32), nullable=False, server_default="timed_mock"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ready"),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("total_marks", sa.Numeric(6, 2), nullable=False, server_default="0.00"),
        sa.Column("hints_allowed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reveal_after_submit", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "mode IN ('practice', 'timed_mock', 'published_assessment')",
            name="ck_exam_defs_mode",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'ready', 'published', 'archived')",
            name="ck_exam_defs_status",
        ),
    )
    op.create_index("ix_exam_definitions_public_id", "exam_definitions", ["public_id"], unique=True)
    op.create_index("ix_exam_definitions_owner_id", "exam_definitions", ["owner_id"])
    op.create_index("ix_exam_definitions_class_id", "exam_definitions", ["class_id"])
    op.create_index("ix_exam_definitions_status", "exam_definitions", ["status"])

    op.create_table(
        "exam_question_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("exam_id", sa.Integer(), sa.ForeignKey("exam_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("question_items.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("order_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("question_type", sa.String(length=24), nullable=False),
        sa.Column("options_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("expected_answer", sa.Text(), nullable=False, server_default=""),
        sa.Column("accepted_answers_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("rubric_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("topic_id", sa.String(length=64), nullable=False),
        sa.Column("concept_id", sa.String(length=64), nullable=False),
        sa.Column("difficulty", sa.String(length=24), nullable=False, server_default="standard"),
        sa.Column("max_marks", sa.Numeric(6, 2), nullable=False, server_default="1.00"),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="verified"),
    )
    op.create_index("ix_exam_question_snapshots_exam_id", "exam_question_snapshots", ["exam_id"])

    op.create_table(
        "exam_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("exam_id", sa.Integer(), sa.ForeignKey("exam_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="in_progress"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submit_request_id", sa.String(length=128), nullable=True),
        sa.Column("total_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("max_score", sa.Numeric(6, 2), nullable=False, server_default="0.00"),
        sa.Column("requires_manual_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("evaluation_summary_json", sa.Text(), nullable=False, server_default="{}"),
        sa.UniqueConstraint("exam_id", "user_id", "attempt_number", name="uq_exam_session_attempt"),
        sa.UniqueConstraint("submit_request_id", name="uq_exam_session_submit_req"),
        sa.CheckConstraint(
            "status IN ('in_progress', 'submitted', 'expired', 'evaluated', 'requires_review')",
            name="ck_exam_sessions_status",
        ),
    )
    op.create_index("ix_exam_sessions_public_id", "exam_sessions", ["public_id"], unique=True)
    op.create_index("ix_exam_sessions_exam_id", "exam_sessions", ["exam_id"])
    op.create_index("ix_exam_sessions_user_id", "exam_sessions", ["user_id"])
    op.create_index("ix_exam_sessions_status", "exam_sessions", ["status"])

    op.create_table(
        "exam_responses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("exam_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_id", sa.Integer(), sa.ForeignKey("exam_question_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("working_lines_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("suggested_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("approved_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("max_score", sa.Numeric(6, 2), nullable=False, server_default="0.00"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("criterion_marks_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("feedback_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("provenance", sa.String(length=32), nullable=False, server_default="needs_clarification"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "snapshot_id", name="uq_exam_response_session_snap"),
        sa.CheckConstraint(
            "status IN ('draft', 'evaluated', 'requires_review', 'adjusted')",
            name="ck_exam_responses_status",
        ),
    )
    op.create_index("ix_exam_responses_session_id", "exam_responses", ["session_id"])
    op.create_index("ix_exam_responses_snapshot_id", "exam_responses", ["snapshot_id"])

    op.create_table(
        "marking_adjustments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("response_id", sa.Integer(), sa.ForeignKey("exam_responses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("teacher_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("previous_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("adjusted_score", sa.Numeric(6, 2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("criterion_overrides_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_marking_adjustments_response_id", "marking_adjustments", ["response_id"])
    op.create_index("ix_marking_adjustments_teacher_id", "marking_adjustments", ["teacher_id"])

    op.create_table(
        "answer_sheet_submissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("exam_session_id", sa.Integer(), sa.ForeignKey("exam_sessions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("class_id", sa.Integer(), sa.ForeignKey("classes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False, server_default="Handwritten Answer Sheet"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="needs_review"),
        sa.Column("total_suggested_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("total_approved_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("max_score", sa.Numeric(6, 2), nullable=False, server_default="0.00"),
        sa.Column("extraction_source", sa.String(length=32), nullable=False, server_default="deterministic_fallback"),
        sa.Column("flags_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("report_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'needs_review', 'evaluated', 'rejected')",
            name="ck_answer_sheet_status",
        ),
    )
    op.create_index("ix_answer_sheet_submissions_public_id", "answer_sheet_submissions", ["public_id"], unique=True)
    op.create_index("ix_answer_sheet_submissions_user_id", "answer_sheet_submissions", ["user_id"])
    op.create_index("ix_answer_sheet_submissions_class_id", "answer_sheet_submissions", ["class_id"])

    op.create_table(
        "answer_sheet_pages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("answer_sheet_submissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("width_px", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("height_px", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extracted_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("corrected_json", sa.Text(), nullable=True),
        sa.Column("flags_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("submission_id", "page_number", name="uq_answer_sheet_page_num"),
    )
    op.create_index("ix_answer_sheet_pages_submission_id", "answer_sheet_pages", ["submission_id"])
    op.create_index("ix_answer_sheet_pages_content_hash", "answer_sheet_pages", ["content_hash"])

    op.create_table(
        "copilot_drafts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("teacher_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("class_id", sa.Integer(), sa.ForeignKey("classes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("draft_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("topic_id", sa.String(length=64), nullable=False, server_default="quadratic"),
        sa.Column("grade_level", sa.String(length=32), nullable=False, server_default="Class 10"),
        sa.Column("prompt_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("provenance", sa.String(length=32), nullable=False, server_default="deterministic_template"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'archived')",
            name="ck_copilot_drafts_status",
        ),
    )
    op.create_index("ix_copilot_drafts_public_id", "copilot_drafts", ["public_id"], unique=True)
    op.create_index("ix_copilot_drafts_teacher_id", "copilot_drafts", ["teacher_id"])

    op.create_table(
        "adaptive_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("teacher_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("class_id", sa.Integer(), sa.ForeignKey("classes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assignment_id", sa.Integer(), sa.ForeignKey("assignments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("topic_id", sa.String(length=64), nullable=False),
        sa.Column("learning_objective", sa.Text(), nullable=False, server_default=""),
        sa.Column("difficulty_range", sa.String(length=64), nullable=False, server_default="foundational..challenge"),
        sa.Column("total_marks", sa.Numeric(6, 2), nullable=False, server_default="0.00"),
        sa.Column("question_pool_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("publish_request_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("publish_request_id", name="uq_adaptive_assignment_pub_req"),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name="ck_adaptive_assignments_status",
        ),
    )
    op.create_index("ix_adaptive_assignments_public_id", "adaptive_assignments", ["public_id"], unique=True)
    op.create_index("ix_adaptive_assignments_teacher_id", "adaptive_assignments", ["teacher_id"])
    op.create_index("ix_adaptive_assignments_class_id", "adaptive_assignments", ["class_id"])

    op.create_table(
        "adaptive_variant_allocations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("adaptive_assignment_id", sa.Integer(), sa.ForeignKey("adaptive_assignments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("variant_tier", sa.String(length=24), nullable=False, server_default="baseline"),
        sa.Column("question_snapshots_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("allocation_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="assigned"),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("adaptive_assignment_id", "student_id", name="uq_adaptive_alloc_assignment_student"),
        sa.CheckConstraint(
            "variant_tier IN ('baseline', 'reinforcement', 'standard', 'stretch')",
            name="ck_adaptive_alloc_tier",
        ),
    )
    op.create_index("ix_adaptive_variant_allocations_adaptive_assignment_id", "adaptive_variant_allocations", ["adaptive_assignment_id"])
    op.create_index("ix_adaptive_variant_allocations_student_id", "adaptive_variant_allocations", ["student_id"])


def downgrade() -> None:
    op.drop_table("adaptive_variant_allocations")
    op.drop_table("adaptive_assignments")
    op.drop_table("copilot_drafts")
    op.drop_table("answer_sheet_pages")
    op.drop_table("answer_sheet_submissions")
    op.drop_table("marking_adjustments")
    op.drop_table("exam_responses")
    op.drop_table("exam_sessions")
    op.drop_table("exam_question_snapshots")
    op.drop_table("exam_definitions")
    op.drop_table("study_tasks")
    op.drop_table("study_plans")
    op.drop_table("question_items")
