"""add oauth identities, 2fa challenges, avatars, profile preferences, and ai conversations

Revision ID: 5d2e3f4a5b6c
Revises: 4c1d2e3f4a5b
Create Date: 2026-12-20 10:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5d2e3f4a5b6c"
down_revision: Union[str, Sequence[str], None] = "4c1d2e3f4a5b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Extend users/sessions and create OAuth, 2FA, avatar, and conversation tables."""
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column(
                "email_verified",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column(
                "two_step_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column(
                "theme",
                sa.String(length=16),
                nullable=False,
                server_default="system",
            )
        )
        batch_op.add_column(
            sa.Column(
                "reduced_motion",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column(
                "avatar_updated_at",
                sa.DateTime(timezone=True),
                nullable=True,
            )
        )
        batch_op.create_check_constraint(
            "ck_users_theme", "theme IN ('system', 'light', 'dark')"
        )

    with op.batch_alter_table("sessions") as batch_op:
        batch_op.add_column(
            sa.Column(
                "reauthenticated_at",
                sa.DateTime(timezone=True),
                nullable=True,
            )
        )

    op.create_table(
        "user_avatars",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("image_data", sa.LargeBinary(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "user_oauth_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_subject", sa.String(length=255), nullable=False),
        sa.Column("provider_email", sa.String(length=255), nullable=True),
        sa.Column(
            "email_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_oauth_provider_subject",
        ),
        sa.UniqueConstraint(
            "user_id",
            "provider",
            name="uq_oauth_user_provider",
        ),
        sa.CheckConstraint(
            "provider IN ('google', 'facebook')",
            name="ck_oauth_provider",
        ),
    )
    op.create_index(
        "ix_user_oauth_identities_user_id",
        "user_oauth_identities",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "auth_challenges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("secret_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "payload_json",
            sa.Text(),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "max_attempts",
            sa.Integer(),
            nullable=False,
            server_default="5",
        ),
        sa.Column(
            "resend_available_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_auth_challenges_public_id",
        "auth_challenges",
        ["public_id"],
        unique=True,
    )
    op.create_index(
        "ix_auth_challenges_purpose",
        "auth_challenges",
        ["purpose"],
        unique=False,
    )
    op.create_index(
        "ix_auth_challenges_user_id",
        "auth_challenges",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_auth_challenges_expires_at",
        "auth_challenges",
        ["expires_at"],
        unique=False,
    )

    op.create_table(
        "conversations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "owner_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "mode",
            sa.String(length=20),
            nullable=False,
            server_default="private",
        ),
        sa.Column("attempt_public_id", sa.String(length=64), nullable=True),
        sa.Column("problem_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("topic", sa.String(length=80), nullable=True),
        sa.Column(
            "title",
            sa.String(length=200),
            nullable=False,
            server_default="New tutoring chat",
        ),
        sa.Column(
            "language",
            sa.String(length=10),
            nullable=False,
            server_default="en",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "mode IN ('private', 'assignment')", name="ck_conversations_mode"
        ),
        sa.CheckConstraint(
            "language IN ('en', 'hi')", name="ck_conversations_language"
        ),
    )
    op.create_index(
        "ix_conversations_public_id",
        "conversations",
        ["public_id"],
        unique=True,
    )
    op.create_index(
        "ix_conversations_owner_id",
        "conversations",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_conversations_attempt_public_id",
        "conversations",
        ["attempt_public_id"],
        unique=False,
    )
    op.create_index(
        "ix_conversations_owner_updated",
        "conversations",
        ["owner_id", "updated_at"],
        unique=False,
    )

    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Integer(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("intent", sa.String(length=64), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("structured_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('user', 'assistant')", name="ck_conv_messages_role"
        ),
    )
    op.create_index(
        "ix_conversation_messages_conversation_id",
        "conversation_messages",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_conv_messages_conv_created",
        "conversation_messages",
        ["conversation_id", "created_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop conversation, challenge, OAuth, and avatar tables and user/session columns."""
    op.drop_index("ix_conv_messages_conv_created", table_name="conversation_messages")
    op.drop_index(
        "ix_conversation_messages_conversation_id",
        table_name="conversation_messages",
    )
    op.drop_table("conversation_messages")

    op.drop_index("ix_conversations_owner_updated", table_name="conversations")
    op.drop_index(
        "ix_conversations_attempt_public_id", table_name="conversations"
    )
    op.drop_index("ix_conversations_owner_id", table_name="conversations")
    op.drop_index("ix_conversations_public_id", table_name="conversations")
    op.drop_table("conversations")

    op.drop_index("ix_auth_challenges_expires_at", table_name="auth_challenges")
    op.drop_index("ix_auth_challenges_user_id", table_name="auth_challenges")
    op.drop_index("ix_auth_challenges_purpose", table_name="auth_challenges")
    op.drop_index("ix_auth_challenges_public_id", table_name="auth_challenges")
    op.drop_table("auth_challenges")

    op.drop_index(
        "ix_user_oauth_identities_user_id", table_name="user_oauth_identities"
    )
    op.drop_table("user_oauth_identities")
    op.drop_table("user_avatars")

    with op.batch_alter_table("sessions") as batch_op:
        batch_op.drop_column("reauthenticated_at")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_theme", type_="check")
        batch_op.drop_column("avatar_updated_at")
        batch_op.drop_column("reduced_motion")
        batch_op.drop_column("theme")
        batch_op.drop_column("two_step_enabled")
        batch_op.drop_column("email_verified")
