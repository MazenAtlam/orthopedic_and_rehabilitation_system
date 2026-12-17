"""Home exercise coaching API: camera/game attempts, adaptive level, adherence."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal, overload

from flask import Blueprint, Response, jsonify, request
from sqlalchemy import select

from app.auth import current_actor, load_actor
from app.errors import ApiError
from app.extensions import db
from app.models import ExerciseAttempt, ExerciseLimit, RehabSession, TreatmentPlan
from app.services.rehab_coach import EXERCISES, adherence, next_level, targets
from app.utils.common import audit

rehab_bp = Blueprint("rehab", __name__)
rehab_bp.before_request(load_actor)


def _plan(plan_id: int) -> TreatmentPlan:
    plan = db.session.get(TreatmentPlan, plan_id)
    if plan is None:
        raise ApiError(404, "not_found", "The requested treatment plan was not found.")
    actor = current_actor()
    if actor.is_patient and actor.patient_id != plan.patient_id:
        raise ApiError(403, "forbidden", "You can only access your own plans.")
    if not (actor.is_patient or actor.is_staff):
        raise ApiError(403, "forbidden", "Patients and clinical staff only.")
    return plan


def _limit(plan: TreatmentPlan) -> ExerciseLimit:
    limit = db.session.get(ExerciseLimit, plan.plan_id)
    if limit is None:
        limit = ExerciseLimit(
            plan_id=plan.plan_id,
            exercise="knee_flexion",
            min_level=1,
            max_level=3,
            max_pain=5,
            sessions_per_week=5,
        )
    return limit


def _attempts(plan_id: int) -> list[ExerciseAttempt]:
    return list(
        db.session.scalars(
            select(ExerciseAttempt)
            .where(ExerciseAttempt.plan_id == plan_id)
            .order_by(ExerciseAttempt.attempt_id)
        )
    )


def _limit_json(limit: ExerciseLimit) -> dict[str, Any]:
    return {
        "exercise": limit.exercise,
        "min_level": limit.min_level,
        "max_level": limit.max_level,
        "max_pain": limit.max_pain,
        "sessions_per_week": limit.sessions_per_week,
    }


def _attempt_json(a: ExerciseAttempt) -> dict[str, Any]:
    return {
        "attempt_id": a.attempt_id,
        "exercise": a.exercise,
        "mode": a.mode,
        "level": a.level,
        "reps_target": a.reps_target,
        "reps_done": a.reps_done,
        "target_angle": float(a.target_angle),
        "best_angle": float(a.best_angle) if a.best_angle is not None else None,
        "form_score": a.form_score,
        "game_score": a.game_score,
        "pain_after": a.pain_after,
        "recorded_at": a.recorded_at.isoformat(),
    }


@rehab_bp.get("/treatment-plans/<int:plan_id>/coach")
def coach(plan_id: int) -> Response:
    """Everything the exercise coach needs: limits, next set, history, adherence."""
    plan = _plan(plan_id)
    limit = _limit(plan)
    attempts = _attempts(plan_id)
    level, reason = next_level(limit, attempts)
    sessions = db.session.scalars(
        select(RehabSession).where(RehabSession.plan_id == plan_id)
    ).all()
    return jsonify(
        {
            "plan_id": plan_id,
            "limits": _limit_json(limit),
            "next": targets(limit.exercise, level) | {"reason": reason},
            "adherence": adherence(plan, limit, attempts, sessions),
            "attempts": [_attempt_json(a) for a in reversed(attempts[-20:])],
        }
    )


@overload
def _int(
    payload: dict[str, Any],
    name: str,
    low: int,
    high: int,
    required: Literal[True] = True,
) -> int: ...


@overload
def _int(
    payload: dict[str, Any], name: str, low: int, high: int, required: Literal[False]
) -> int | None: ...


def _int(
    payload: dict[str, Any], name: str, low: int, high: int, required: bool = True
) -> int | None:
    raw = payload.get(name)
    if raw is None and not required:
        return None
    try:
        if raw is None:
            raise ValueError
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ApiError(
            422, "validation_error", f"{name} must be a whole number."
        ) from exc
    if not low <= value <= high:
        raise ApiError(422, "validation_error", f"{name} must be {low}-{high}.")
    return value


@rehab_bp.post("/treatment-plans/<int:plan_id>/exercise-attempts")
def record_attempt(plan_id: int) -> tuple[Response, int]:
    plan = _plan(plan_id)
    payload = request.get_json(silent=True) or {}
    mode = payload.get("mode")
    if mode not in ("assessment", "game", "manual"):
        raise ApiError(
            422, "validation_error", "mode must be assessment, game or manual."
        )
    limit = _limit(plan)
    level = _int(payload, "level", limit.min_level, limit.max_level)
    goal = targets(limit.exercise, level)  # targets come from the level, not the client
    best = payload.get("best_angle")
    attempt = ExerciseAttempt(
        plan_id=plan_id,
        exercise=limit.exercise,
        mode=mode,
        level=level,
        reps_target=goal["reps_target"],
        reps_done=_int(payload, "reps_done", 0, 200),
        target_angle=Decimal(goal["target_angle"]),
        best_angle=Decimal(str(round(float(best), 1))) if best is not None else None,
        form_score=_int(payload, "form_score", 0, 100, required=False),
        game_score=_int(payload, "game_score", 0, 1_000_000, required=False),
        pain_after=_int(payload, "pain_after", 0, 10, required=False),
        recorded_by=current_actor().user_id,
    )
    db.session.add(attempt)
    db.session.flush()
    audit(db.session, "rehab.exercise_attempt", f"treatment_plan/{plan_id}")
    db.session.commit()
    return jsonify(_attempt_json(attempt)), 201


@rehab_bp.put("/treatment-plans/<int:plan_id>/exercise-limits")
def set_limits(plan_id: int) -> Response:
    """Therapist (clinical staff) sets the allowed difficulty range."""
    plan = _plan(plan_id)
    actor = current_actor()
    if not actor.is_staff:
        raise ApiError(403, "forbidden", "Only clinical staff set exercise limits.")
    payload = request.get_json(silent=True) or {}
    exercise = payload.get("exercise", "knee_flexion")
    if exercise not in EXERCISES:
        raise ApiError(422, "validation_error", "Unknown exercise.")
    low = _int(payload, "min_level", 1, 5)
    high = _int(payload, "max_level", 1, 5)
    if low > high:
        raise ApiError(422, "validation_error", "min_level must not exceed max_level.")
    limit = db.session.get(ExerciseLimit, plan.plan_id) or ExerciseLimit(
        plan_id=plan.plan_id
    )
    limit.exercise = exercise
    limit.min_level, limit.max_level = low, high
    limit.max_pain = _int(payload, "max_pain", 0, 10)
    limit.sessions_per_week = _int(payload, "sessions_per_week", 1, 7)
    limit.set_by = actor.staff_id
    db.session.add(limit)
    audit(db.session, "rehab.exercise_limits", f"treatment_plan/{plan_id}")
    db.session.commit()
    return jsonify(_limit_json(limit))
