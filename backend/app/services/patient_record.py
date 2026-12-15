"""Patient record helpers: duplicate detection (2.31) and encounters/ADT (2.11,
7.24-7.26)."""

from __future__ import annotations

from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.hl7 import builders
from app.hl7.outbox import emit
from app.models import (
    Encounter,
    EncounterClass,
    EncounterEvent,
    EncounterEventType,
    EncounterStatus,
    Patient,
    Staff,
)


def _digits(value: str | None) -> str:
    return "".join(ch for ch in (value or "") if ch.isdigit())


def _name(value: str | None) -> str:
    return " ".join((value or "").lower().split())


def duplicate_score(a: Patient, b: Patient) -> tuple[int, list[str]]:
    """Weighted match score 0-100 with the reasons (probabilistic matching)."""
    score = 0
    reasons: list[str] = []
    if a.national_id and a.national_id == b.national_id:
        score += 60
        reasons.append("same national ID")
    similarity = SequenceMatcher(None, _name(a.full_name), _name(b.full_name)).ratio()
    if similarity >= 0.85:
        score += 25 if similarity < 1 else 30
        reasons.append(f"similar name ({similarity:.0%})")
    if a.birth_date == b.birth_date:
        score += 20
        reasons.append("same date of birth")
    if _digits(a.phone) and _digits(a.phone) == _digits(b.phone):
        score += 15
        reasons.append("same phone")
    return min(score, 100), reasons


def find_duplicates(
    session: Session, patient: Patient | None = None, threshold: int = 45
) -> list[dict[str, Any]]:
    patients = list(session.scalars(select(Patient).order_by(Patient.patient_id)))
    pairs = []
    candidates = [patient] if patient is not None else patients
    seen: set[tuple[int, int]] = set()
    for a in candidates:
        for b in patients:
            if a.patient_id == b.patient_id:
                continue
            key = tuple(sorted((a.patient_id, b.patient_id)))
            if key in seen:
                continue
            seen.add(key)  # type: ignore[arg-type]
            score, reasons = duplicate_score(a, b)
            if score >= threshold:
                pairs.append(
                    {
                        "score": score,
                        "reasons": reasons,
                        "patients": [
                            {
                                "patient_id": p.patient_id,
                                "mrn": p.mrn,
                                "full_name": p.full_name,
                                "birth_date": p.birth_date.isoformat(),
                            }
                            for p in (a, b)
                        ],
                    }
                )
    return sorted(pairs, key=lambda p: -p["score"])


def _adt(session: Session, event: str, encounter: Encounter, patient: Patient) -> None:
    attending = (
        session.get(Staff, encounter.attending_id) if encounter.attending_id else None
    )
    emit(
        session,
        builders.adt(
            event,
            patient,
            patient_class={"inpatient": "I", "emergency": "E", "outpatient": "O"}[
                encounter.encounter_class.value
            ],
            attending=attending,
            visit_number=f"ENC{encounter.encounter_id}",
            location=encounter.location,
            admit=encounter.started_at,
            discharge=encounter.ended_at,
        ),
        patient_id=patient.patient_id,
        trigger=f"encounter:{encounter.encounter_id}",
    )


def start_encounter(
    session: Session,
    *,
    patient: Patient,
    user_id: int,
    encounter_class: str,
    location: str | None,
    reason: str | None,
    attending_id: int | None,
) -> Encounter:
    try:
        kind = EncounterClass(encounter_class)
    except ValueError as exc:
        raise ApiError(
            422, "value", "encounter_class must be outpatient, inpatient or emergency."
        ) from exc
    if kind is EncounterClass.inpatient:
        open_stay = session.scalar(
            select(Encounter).where(
                Encounter.patient_id == patient.patient_id,
                Encounter.encounter_class == EncounterClass.inpatient,
                Encounter.status == EncounterStatus.in_progress,
            )
        )
        if open_stay is not None:
            raise ApiError(409, "conflict", "The patient is already admitted.")
        if not location:
            raise ApiError(422, "value", "An admission needs a ward/bed location.")
    encounter = Encounter(
        patient_id=patient.patient_id,
        encounter_class=kind,
        location=(location or "").strip()[:60] or None,
        reason=(reason or "").strip()[:255] or None,
        attending_id=attending_id,
        started_at=datetime.now(timezone.utc),
    )
    session.add(encounter)
    session.flush()
    event = (
        EncounterEventType.admit
        if kind is EncounterClass.inpatient
        else EncounterEventType.visit
    )
    session.add(
        EncounterEvent(
            encounter_id=encounter.encounter_id,
            event_type=event,
            location=encounter.location,
            recorded_by=user_id,
        )
    )
    _adt(
        session,
        "A01" if kind is EncounterClass.inpatient else "A04",
        encounter,
        patient,
    )
    return encounter


def transfer(
    session: Session, encounter: Encounter, *, user_id: int, location: str
) -> Encounter:
    if (
        encounter.status is not EncounterStatus.in_progress
        or encounter.encounter_class is not EncounterClass.inpatient
    ):
        raise ApiError(409, "conflict", "Only a current admission can be transferred.")
    if not location or not location.strip():
        raise ApiError(422, "value", "Give the new location.")
    encounter.location = location.strip()[:60]
    session.add(
        EncounterEvent(
            encounter_id=encounter.encounter_id,
            event_type=EncounterEventType.transfer,
            location=encounter.location,
            recorded_by=user_id,
        )
    )
    session.flush()
    _adt(session, "A02", encounter, session.get_one(Patient, encounter.patient_id))
    return encounter


def finish(
    session: Session, encounter: Encounter, *, user_id: int, disposition: str | None
) -> Encounter:
    if encounter.status is not EncounterStatus.in_progress:
        raise ApiError(409, "conflict", "This encounter is already closed.")
    encounter.status = EncounterStatus.finished
    encounter.ended_at = datetime.now(timezone.utc)
    encounter.discharge_disposition = (disposition or "").strip()[:60] or None
    if encounter.encounter_class is EncounterClass.inpatient:
        session.add(
            EncounterEvent(
                encounter_id=encounter.encounter_id,
                event_type=EncounterEventType.discharge,
                location=encounter.location,
                recorded_by=user_id,
            )
        )
        session.flush()
        _adt(session, "A03", encounter, session.get_one(Patient, encounter.patient_id))
    session.flush()
    return encounter
