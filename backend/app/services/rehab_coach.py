"""Adaptive difficulty (B1.3) and adherence score (B1.6) for home exercise plans."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

from app.models import ExerciseAttempt, ExerciseLimit, RehabSession, TreatmentPlan

EXERCISES: dict[str, dict[str, Any]] = {
    # Knee flexion: hip-knee-ankle angle bends from ~180 (straight) towards the target.
    "knee_flexion": {
        "label": "Seated knee bend",
        "joint": "knee",
        "base_angle": 60,
        "step": 15,
    },
    "shoulder_flexion": {
        "label": "Arm raise",
        "joint": "shoulder",
        "base_angle": 60,
        "step": 20,
    },
}


def targets(exercise: str, level: int) -> dict[str, Any]:
    """Reps and target joint angle (degrees of movement) for a difficulty level."""
    spec = EXERCISES[exercise]
    return {
        "exercise": exercise,
        "label": spec["label"],
        "joint": spec["joint"],
        "level": level,
        "reps_target": 5 + 2 * level,
        "target_angle": min(spec["base_angle"] + spec["step"] * (level - 1), 140),
    }


def next_level(
    limit: ExerciseLimit, attempts: list[ExerciseAttempt]
) -> tuple[int, str]:
    """Move up after good sets, down after pain or struggle, always inside the
    therapist's range."""
    recent = attempts[-3:]
    if not recent:
        return limit.min_level, "Starting at the lowest level your therapist set."
    level = recent[-1].level
    last = recent[-1]
    if last.pain_after is not None and last.pain_after > limit.max_pain:
        new, why = (
            level - 1,
            (
                f"Pain {last.pain_after}/10 is above your "
                f"limit of {limit.max_pain}: easier set."
            ),
        )
    elif last.reps_done < 0.6 * last.reps_target:
        new, why = level - 1, "Fewer than 60% of the reps were done: easier set."
    elif len(recent) == 3 and all(
        a.level == level
        and a.reps_done >= a.reps_target
        and (a.form_score or 0) >= 80
        and (a.pain_after or 0) <= min(3, limit.max_pain)
        for a in recent
    ):
        new, why = (
            level + 1,
            "Three complete sets with good form and low pain: harder set.",
        )
    else:
        new, why = level, "Keep this level until three good sets in a row."
    clamped = max(limit.min_level, min(limit.max_level, new))
    if clamped != new:
        why += f" Held at level {clamped} by your therapist's limits."
    return clamped, why


def adherence(
    plan: TreatmentPlan,
    limit: ExerciseLimit,
    attempts: Iterable[ExerciseAttempt],
    sessions: Iterable[RehabSession],
    today: date | None = None,
) -> dict[str, Any]:
    """Share of expected practice days actually done, with the last 14 days."""
    today = today or date.today()
    end = min(today, plan.end_date) if plan.end_date else today
    days = max((end - plan.start_date).days + 1, 0)
    expected = round(days * limit.sessions_per_week / 7)
    done_days = {a.recorded_at.date() for a in attempts} | {
        s.session_date for s in sessions
    }
    done_days = {d for d in done_days if plan.start_date <= d <= end}
    score = 100 if expected == 0 else min(100, round(100 * len(done_days) / expected))
    streak, day = 0, end
    while day in done_days:
        streak += 1
        day -= timedelta(days=1)
    recent = [
        {
            "date": (end - timedelta(days=i)).isoformat(),
            "done": (end - timedelta(days=i)) in done_days,
        }
        for i in range(13, -1, -1)
    ]
    band = "good" if score >= 80 else "fair" if score >= 50 else "low"
    return {
        "score": score,
        "band": band,
        "practice_days": len(done_days),
        "expected_days": expected,
        "current_streak": streak,
        "last_14_days": recent,
    }
