"""add classroom capacity, enrollment_open, idempotent request_id, and scalability indexes

Revision ID: 3b9c1d2e3f4a
Revises: 2a8b9c0d1e2f
Create Date: 2026-12-17 22:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3b9c1d2e3f4a"
down_revision: Union[str, Sequence[str], None] = "2a8b9c0d1e2f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Safely upgrade classrooms for configured capacity (100..1000) without dropping data."""
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT c.id, COUNT(m.id) AS enrolled "
            "FROM classes c LEFT JOIN memberships m ON m.class_id = c.id "
            "GROUP BY c.id"
        )
    ).all()

    oversized = [(row[0], int(row[1])) for row in rows if int(row[1]) > 1000]
    if oversized:
        details = ", ".join(f"class_id={cid} (enrolled={cnt})" for cid, cnt in oversized)
        raise RuntimeError(
            "Migration blocked to preserve student memberships: existing classrooms exceed the "
            f"1,000-student maximum capacity ({details}). Split or archive classes before upgrading."
        )

    with op.batch_alter_table("classes") as batch_op:
        batch_op.add_column(
            sa.Column("max_students", sa.Integer(), nullable=False, server_default="100")
        )
        batch_op.add_column(
            sa.Column("enrollment_open", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch_op.add_column(
            sa.Column("request_id", sa.String(length=64), nullable=True)
        )

    # Upsize existing classrooms with >100 enrolled students to the smallest valid step of 100.
    for class_id, enrolled in rows:
        cnt = int(enrolled)
        if cnt > 100:
            fitted_cap = min(1000, ((cnt + 99) // 100) * 100)
            bind.execute(
                sa.text("UPDATE classes SET max_students = :cap WHERE id = :cid"),
                {"cap": fitted_cap, "cid": class_id},
            )

    with op.batch_alter_table("classes") as batch_op:
        batch_op.create_check_constraint(
            "ck_classes_max_students",
            "max_students IN (100, 200, 300, 400, 500, 600, 700, 800, 900, 1000)",
        )
        batch_op.create_unique_constraint(
            "uq_classes_teacher_request",
            ["teacher_id", "request_id"],
        )
        batch_op.create_index("ix_classes_teacher_id", ["teacher_id"], unique=False)

    with op.batch_alter_table("memberships") as batch_op:
        batch_op.create_index("ix_memberships_student_id", ["student_id"], unique=False)

    with op.batch_alter_table("sessions") as batch_op:
        batch_op.create_index("ix_sessions_expires_at", ["expires_at"], unique=False)


def downgrade() -> None:
    """Revert classroom capacity and scalability index changes."""
    with op.batch_alter_table("sessions") as batch_op:
        batch_op.drop_index("ix_sessions_expires_at")

    with op.batch_alter_table("memberships") as batch_op:
        batch_op.drop_index("ix_memberships_student_id")

    with op.batch_alter_table("classes") as batch_op:
        batch_op.drop_index("ix_classes_teacher_id")
        batch_op.drop_constraint("uq_classes_teacher_request", type_="unique")
        batch_op.drop_constraint("ck_classes_max_students", type_="check")
        batch_op.drop_column("request_id")
        batch_op.drop_column("enrollment_open")
        batch_op.drop_column("max_students")
