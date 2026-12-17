"""Clinical events → HL7 messages (event triggers, lecture 7).

Each helper builds the message for one EMR event and queues it in the
current transaction. Messaging never blocks the clinical action: errors are
logged and the change still commits.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.hl7 import builders
from app.hl7.outbox import emit

log = logging.getLogger(__name__)


def _safe(
    build: Callable[[], Any], session: Session, patient_id: int | None, trigger: str
) -> None:
    try:
        emit(session, build(), patient_id=patient_id, trigger=trigger)
    except Exception:  # pragma: no cover
        log.exception("HL7 event %s was not queued", trigger)


def patient_registered(session: Session, patient: Any) -> None:
    _safe(
        lambda: builders.adt("A04", patient),
        session,
        patient.patient_id,
        f"patient:{patient.patient_id}",
    )


def patient_updated(session: Session, patient: Any) -> None:
    _safe(
        lambda: builders.adt("A08", patient),
        session,
        patient.patient_id,
        f"patient:{patient.patient_id}",
    )


def appointment_event(session: Session, event: str, appointment: Any) -> None:
    """S12 booked, S13 rescheduled, S15 cancelled."""
    _safe(
        lambda: builders.siu(
            event, appointment, appointment.patient, getattr(appointment, "staff", None)
        ),
        session,
        appointment.patient_id,
        f"appointment:{appointment.appointment_id}",
    )


def imaging_result_final(
    session: Session, scan: Any, result: Any, reviewer: Any | None
) -> None:
    """ORU^R01 when a clinician accepts the AI-assisted imaging finding."""
    observations = [
        {
            "type": "ST",
            "code": "18782-3",
            "name": "Radiology Study observation (narrative)",
            "coding_system": "LN",
            "value": result.finding or "No finding",
        },
        {
            "type": "TX",
            "code": "19005-8",
            "name": "Radiology Imaging study [Impression] (narrative)",
            "coding_system": "LN",
            "value": result.report_text or "",
        },
        {
            "type": "ST",
            "code": "AI-MODEL",
            "name": "Decision support model version",
            "value": result.model_version,
        },
    ]
    request = {
        "placer": f"SCAN{scan.scan_id}",
        "filler": scan.study_uid[-20:],
        "code": "18748-4",
        "name": "Diagnostic imaging study",
        "coding_system": "LN",
        "observed_at": scan.uploaded_at,
        "accession": f"SCAN{scan.scan_id}",
        "section": "RAD",
        "interpreter": reviewer.full_name if reviewer is not None else None,
    }
    _safe(
        lambda: builders.oru(scan.patient, request, observations),
        session,
        scan.patient_id,
        f"cdss_result:{result.result_id}",
    )
