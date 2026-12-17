"""Home exercise coaching: camera-assessed attempts and therapist limits (B1.1-B1.3,
B1.6)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    SmallInteger,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ExerciseLimit(Base):
    """Difficulty range a therapist allows for a plan (adaptive difficulty stays
    inside it)."""

    __tablename__ = "exercise_limit"
    __table_args__ = (
        CheckConstraint(
            (
                "min_level BETWEEN 1 AND 5 AND max_level "
                "BETWEEN 1 AND 5 AND min_level <= max_level"
            ),
            name="exercise_limit_levels",
        ),
        CheckConstraint("max_pain BETWEEN 0 AND 10", name="exercise_limit_pain"),
    )

    plan_id: Mapped[int] = mapped_column(
        ForeignKey("treatment_plan.plan_id", ondelete="RESTRICT"), primary_key=True
    )
    exercise: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default="knee_flexion"
    )
    min_level: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default="1"
    )
    max_level: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default="3"
    )
    max_pain: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default="5"
    )
    sessions_per_week: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default="5"
    )
    set_by: Mapped[int | None] = mapped_column(
        ForeignKey("staff.staff_id", ondelete="RESTRICT"), nullable=True
    )


class ExerciseAttempt(Base):
    """One practice set: assessed by the camera coach or game, or entered manually."""

    __tablename__ = "exercise_attempt"
    __table_args__ = (
        CheckConstraint(
            "mode IN ('assessment', 'game', 'manual')", name="exercise_attempt_mode"
        ),
        CheckConstraint("level BETWEEN 1 AND 5", name="exercise_attempt_level"),
        CheckConstraint(
            "reps_done >= 0 AND reps_target > 0", name="exercise_attempt_reps"
        ),
        CheckConstraint(
            "pain_after IS NULL OR pain_after BETWEEN 0 AND 10",
            name="exercise_attempt_pain",
        ),
    )

    attempt_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("treatment_plan.plan_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    exercise: Mapped[str] = mapped_column(String(40), nullable=False)
    mode: Mapped[str] = mapped_column(String(12), nullable=False)
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reps_target: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reps_done: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    target_angle: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False)
    best_angle: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    form_score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)  # 0-100
    game_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pain_after: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    recorded_by: Mapped[int] = mapped_column(
        ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
