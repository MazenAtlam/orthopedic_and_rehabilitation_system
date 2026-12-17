"""Home exercise coaching: attempts and therapist limits (B1.1-B1.3, B1.6).

Revision ID: 0011_exercise_coaching
Revises: 0010_record_versions
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_exercise_coaching"
down_revision = "0010_record_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exercise_limit",
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column(
            "exercise", sa.String(40), server_default="knee_flexion", nullable=False
        ),
        sa.Column("min_level", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("max_level", sa.SmallInteger(), server_default="3", nullable=False),
        sa.Column("max_pain", sa.SmallInteger(), server_default="5", nullable=False),
        sa.Column(
            "sessions_per_week", sa.SmallInteger(), server_default="5", nullable=False
        ),
        sa.Column("set_by", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "min_level BETWEEN 1 AND 5 AND max_level BETWEEN 1 AND 5 AND min_level <= max_level",
            name="exercise_limit_levels",
        ),
        sa.CheckConstraint("max_pain BETWEEN 0 AND 10", name="exercise_limit_pain"),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["treatment_plan.plan_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["set_by"], ["staff.staff_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("plan_id"),
    )
    op.create_table(
        "exercise_attempt",
        sa.Column(
            "attempt_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("exercise", sa.String(40), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("reps_target", sa.SmallInteger(), nullable=False),
        sa.Column("reps_done", sa.SmallInteger(), nullable=False),
        sa.Column("target_angle", sa.Numeric(5, 1), nullable=False),
        sa.Column("best_angle", sa.Numeric(5, 1), nullable=True),
        sa.Column("form_score", sa.SmallInteger(), nullable=True),
        sa.Column("game_score", sa.Integer(), nullable=True),
        sa.Column("pain_after", sa.SmallInteger(), nullable=True),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "mode IN ('assessment', 'game', 'manual')", name="exercise_attempt_mode"
        ),
        sa.CheckConstraint("level BETWEEN 1 AND 5", name="exercise_attempt_level"),
        sa.CheckConstraint(
            "reps_done >= 0 AND reps_target > 0", name="exercise_attempt_reps"
        ),
        sa.CheckConstraint(
            "pain_after IS NULL OR pain_after BETWEEN 0 AND 10",
            name="exercise_attempt_pain",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["treatment_plan.plan_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["recorded_by"], ["user.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("attempt_id"),
    )
    op.create_index("ix_exercise_attempt_plan_id", "exercise_attempt", ["plan_id"])


def downgrade() -> None:
    op.drop_index("ix_exercise_attempt_plan_id", table_name="exercise_attempt")
    op.drop_table("exercise_attempt")
    op.drop_table("exercise_limit")
