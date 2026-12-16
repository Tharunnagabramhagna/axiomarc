"""add integration fields for auth, classroom, and tutor state

Revision ID: 2a8b9c0d1e2f
Revises: 1ef9d92d240a
Create Date: 2026-12-16 16:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2a8b9c0d1e2f'
down_revision: Union[str, Sequence[str], None] = '1ef9d92d240a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema with backend/frontend integration fields."""
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(
            sa.Column('name', sa.String(length=150), nullable=False, server_default='')
        )
        batch_op.add_column(
            sa.Column('language', sa.String(length=10), nullable=True)
        )
        batch_op.create_check_constraint(
            'ck_users_language',
            "language IS NULL OR language IN ('en', 'hi')",
        )

    with op.batch_alter_table('classes') as batch_op:
        batch_op.add_column(
            sa.Column('public_id', sa.String(length=64), nullable=True)
        )
        batch_op.create_index('ix_classes_public_id', ['public_id'], unique=True)

    with op.batch_alter_table('assignments') as batch_op:
        batch_op.add_column(
            sa.Column('public_id', sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column('version', sa.Integer(), nullable=False, server_default='1')
        )
        batch_op.create_index('ix_assignments_public_id', ['public_id'], unique=True)

    with op.batch_alter_table('attempts') as batch_op:
        batch_op.add_column(
            sa.Column('public_id', sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column('version', sa.Integer(), nullable=False, server_default='1')
        )
        batch_op.add_column(
            sa.Column('language', sa.String(length=10), nullable=False, server_default='en')
        )
        batch_op.add_column(
            sa.Column(
                'confirmation_status',
                sa.String(length=32),
                nullable=False,
                server_default='awaiting_confirmation',
            )
        )
        batch_op.add_column(
            sa.Column('extracted_problem_text', sa.Text(), nullable=False, server_default='')
        )
        batch_op.add_column(
            sa.Column('extracted_equations_json', sa.Text(), nullable=False, server_default='[]')
        )
        batch_op.add_column(
            sa.Column('extracted_lines_json', sa.Text(), nullable=False, server_default='[]')
        )
        batch_op.add_column(
            sa.Column('confirmed_problem_text', sa.Text(), nullable=False, server_default='')
        )
        batch_op.add_column(
            sa.Column('confirmed_equations_json', sa.Text(), nullable=False, server_default='[]')
        )
        batch_op.add_column(
            sa.Column('confirmed_lines_json', sa.Text(), nullable=False, server_default='[]')
        )
        batch_op.add_column(
            sa.Column('last_checked_lines_json', sa.Text(), nullable=False, server_default='[]')
        )
        batch_op.add_column(
            sa.Column('attempt_count', sa.Integer(), nullable=False, server_default='0')
        )
        batch_op.add_column(
            sa.Column('answer_locked', sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch_op.create_index('ix_attempts_public_id', ['public_id'], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('attempts') as batch_op:
        batch_op.drop_index('ix_attempts_public_id')
        batch_op.drop_column('answer_locked')
        batch_op.drop_column('attempt_count')
        batch_op.drop_column('last_checked_lines_json')
        batch_op.drop_column('confirmed_lines_json')
        batch_op.drop_column('confirmed_equations_json')
        batch_op.drop_column('confirmed_problem_text')
        batch_op.drop_column('extracted_lines_json')
        batch_op.drop_column('extracted_equations_json')
        batch_op.drop_column('extracted_problem_text')
        batch_op.drop_column('confirmation_status')
        batch_op.drop_column('language')
        batch_op.drop_column('version')
        batch_op.drop_column('public_id')

    with op.batch_alter_table('assignments') as batch_op:
        batch_op.drop_index('ix_assignments_public_id')
        batch_op.drop_column('version')
        batch_op.drop_column('public_id')

    with op.batch_alter_table('classes') as batch_op:
        batch_op.drop_index('ix_classes_public_id')
        batch_op.drop_column('public_id')

    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_constraint('ck_users_language', type_='check')
        batch_op.drop_column('language')
        batch_op.drop_column('name')
