"""canonicalize legacy join codes and add composite roster index

Revision ID: 4c1d2e3f4a5b
Revises: 3b9c1d2e3f4a
Create Date: 2026-12-17 23:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4c1d2e3f4a5b"
down_revision: Union[str, Sequence[str], None] = "3b9c1d2e3f4a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Canonicalize legacy join codes to uppercase/trimmed and index roster order."""
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, join_code FROM classes")).all()
    seen: dict[str, int] = {}
    updates: list[tuple[int, str]] = []
    for cid, raw_code in rows:
        canonical = (raw_code or "").strip().upper()
        if canonical in seen:
            raise RuntimeError(
                "Migration blocked: case/whitespace collision detected in legacy classes.join_code "
                f"(class_id={seen[canonical]} and class_id={cid} normalize to {canonical})."
            )
        seen[canonical] = int(cid)
        if canonical != raw_code:
            updates.append((int(cid), canonical))

    for cid, canonical in updates:
        bind.execute(
            sa.text("UPDATE classes SET join_code = :code WHERE id = :cid"),
            {"code": canonical, "cid": cid},
        )

    with op.batch_alter_table("memberships") as batch_op:
        batch_op.create_index(
            "ix_memberships_class_joined",
            ["class_id", "joined_at", "id"],
            unique=False,
        )


def downgrade() -> None:
    """Remove composite roster pagination index."""
    with op.batch_alter_table("memberships") as batch_op:
        batch_op.drop_index("ix_memberships_class_joined")
