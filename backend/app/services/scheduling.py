"""Smart waiting list (B4.1) and what-if scheduling simulator (B4.2)."""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClinicalOrder, Observation, OrderStatus, Patient

PAIN_LOINC = "72514-3"
PRIORITY_POINTS = {"stat": 100, "urgent": 50, "routine": 10}
TARGET_DAYS = {"stat": 1, "urgent": 3, "routine": 14}


def _age(birth: date, today: date) -> int:
    return (
        today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    )


def waiting_list(session: Session, now: datetime | None = None) -> list[dict[str, Any]]:
    """Rank unscheduled orders by clinical priority, waiting time, pain and age.

    The score is transparent: every item lists the reasons that made it up,
    so staff can see why one patient is above another.
    """
    now = now or datetime.now(timezone.utc)
    orders = session.scalars(
        select(ClinicalOrder).where(ClinicalOrder.status == OrderStatus.requested)
    ).all()
    patients = {p.patient_id: p for p in session.scalars(select(Patient)).all()}
    pain: dict[int, float] = {}
    for obs in session.scalars(
        select(Observation)
        .where(Observation.loinc_code == PAIN_LOINC)
        .order_by(Observation.observation_id)
    ):
        if obs.value_numeric is not None:
            pain[obs.patient_id] = float(obs.value_numeric)  # newest wins

    items: list[dict[str, Any]] = []
    for order in orders:
        patient = patients.get(order.patient_id)
        priority = order.priority.value
        ordered = (
            order.ordered_at
            if order.ordered_at.tzinfo
            else order.ordered_at.replace(tzinfo=timezone.utc)
        )
        waited = max(0.0, (now - ordered).total_seconds() / 86400)
        reasons = [f"{priority} priority (+{PRIORITY_POINTS[priority]})"]
        score = PRIORITY_POINTS[priority]
        wait_points = min(60, round(waited * 2))
        if wait_points:
            score += wait_points
            reasons.append(f"waiting {waited:.1f} days (+{wait_points})")
        level = pain.get(order.patient_id)
        if level is not None and level >= 4:
            score += round(level * 3)
            reasons.append(f"pain {level:g}/10 (+{round(level * 3)})")
        age = _age(patient.birth_date, now.date()) if patient else None
        if age is not None and age >= 65:
            score += 5
            reasons.append(f"age {age} (+5)")
        target = TARGET_DAYS[priority]
        items.append(
            {
                "order_id": order.order_id,
                "patient_id": order.patient_id,
                "patient_name": patient.full_name if patient else None,
                "mrn": patient.mrn if patient else None,
                "category": order.category.value,
                "display": order.display,
                "priority": priority,
                "waited_days": round(waited, 1),
                "target_days": target,
                "overdue": waited > target,
                "pain": level,
                "score": score,
                "reasons": reasons,
            }
        )
    items.sort(key=lambda i: (-i["score"], -i["waited_days"]))
    for rank, item in enumerate(items, start=1):
        item["rank"] = rank
    return items


LIMITS = {
    "rooms": (1, 20),
    "slot_minutes": (5, 240),
    "hours_per_day": (1, 24),
    "days": (1, 90),
    "daily_demand": (0, 1000),
    "backlog": (0, 10000),
    "no_show_rate": (0.0, 0.9),
}


def simulate(params: dict[str, Any]) -> dict[str, Any]:
    """Day-by-day queue model: arrivals join the queue, capacity serves it.

    Booked slots lost to no-shows are rebooked (the patient stays in the queue).
    Mean wait uses Little's law: average queue / average throughput.
    """
    p = {k: params[k] for k in LIMITS}
    capacity = p["rooms"] * math.floor(p["hours_per_day"] * 60 / p["slot_minutes"])
    queue = float(p["backlog"])
    timeline, served_total, used_total = [], 0.0, 0.0
    for day in range(1, p["days"] + 1):
        queue += p["daily_demand"]
        booked = min(queue, capacity)
        served = booked * (1 - p["no_show_rate"])
        queue -= served
        served_total += served
        used_total += booked
        timeline.append(
            {
                "day": day,
                "queue": round(queue, 1),
                "served": round(served, 1),
                "utilisation": round(booked / capacity, 3) if capacity else 0,
            }
        )
    throughput = served_total / p["days"]
    mean_queue = sum(t["queue"] for t in timeline) / len(timeline)
    net = capacity * (1 - p["no_show_rate"]) - p["daily_demand"]
    return {
        "capacity_per_day": capacity,
        "effective_capacity_per_day": round(capacity * (1 - p["no_show_rate"]), 1),
        "final_backlog": round(queue, 1),
        "mean_wait_days": round(mean_queue / throughput, 1) if throughput else None,
        "mean_utilisation": (
            round(used_total / (capacity * p["days"]), 3) if capacity else 0
        ),
        "days_to_clear_backlog": (
            math.ceil(p["backlog"] / net)
            if net > 0 and p["backlog"]
            else (0 if not p["backlog"] else None)
        ),
        "stable": net >= 0,
        "timeline": timeline,
    }
