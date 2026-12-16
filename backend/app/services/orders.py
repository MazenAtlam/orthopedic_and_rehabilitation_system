"""Orders, RIS workflow, observations and radiology reports (lectures 2-4).

Status machine for imaging orders (4.8, 4.9)::

    requested → scheduled → arrived → in_progress → completed → reported
         └──────────┴──────────┴──── cancelled (any time before completion)

Lab orders skip "arrived" (specimen workflow); rehab orders end at completed.
Every change is stored in ``order_status_event`` with the actor and time, which
gives turnaround times for the RIS dashboard. New and cancelled orders send
ORM^O01; a signed radiology report or final lab result sends ORU^R01.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.hl7 import builders
from app.hl7.outbox import emit
from app.models import (
    ClinicalOrder,
    Observation,
    ObservationStatus,
    OrderCategory,
    OrderPriority,
    OrderStatus,
    OrderStatusEvent,
    Patient,
    RadiologyReport,
    ReportStatus,
    Scan,
    Staff,
    StaffType,
)

S = OrderStatus
TRANSITIONS: dict[OrderCategory, dict[OrderStatus, set[OrderStatus]]] = {
    OrderCategory.imaging: {
        S.requested: {S.scheduled, S.cancelled},
        S.scheduled: {S.arrived, S.scheduled, S.cancelled},
        S.arrived: {S.in_progress, S.cancelled},
        S.in_progress: {S.completed},
        S.completed: {S.reported},
    },
    OrderCategory.lab: {
        S.requested: {S.scheduled, S.in_progress, S.cancelled},
        S.scheduled: {S.in_progress, S.cancelled},
        S.in_progress: {S.completed},
        S.completed: {S.reported},
    },
    OrderCategory.rehab: {
        S.requested: {S.scheduled, S.cancelled},
        S.scheduled: {S.in_progress, S.cancelled},
        S.in_progress: {S.completed},
    },
}

# Small, documented catalogue of orderable items (LOINC codes; prices in EGP).
CATALOGUE: list[dict[str, Any]] = [
    {
        "category": "imaging",
        "code": "36554-4",
        "display": "XR Knee 3 views",
        "modality": "DX",
        "body_part": "KNEE",
        "duration": 15,
        "price": "350.00",
    },
    {
        "category": "imaging",
        "code": "37637-6",
        "display": "XR Wrist 3 views",
        "modality": "DX",
        "body_part": "WRIST",
        "duration": 15,
        "price": "300.00",
    },
    {
        "category": "imaging",
        "code": "24816-1",
        "display": "CT Knee without contrast",
        "modality": "CT",
        "body_part": "KNEE",
        "duration": 30,
        "price": "1800.00",
    },
    {
        "category": "imaging",
        "code": "24942-5",
        "display": "MR Knee without contrast",
        "modality": "MR",
        "body_part": "KNEE",
        "duration": 45,
        "price": "3200.00",
    },
    {
        "category": "imaging",
        "code": "24990-4",
        "display": "MR Lumbar spine without contrast",
        "modality": "MR",
        "body_part": "LSPINE",
        "duration": 45,
        "price": "3400.00",
    },
    # Studies without a code in the LOINC subset above use local codes.
    {
        "category": "imaging",
        "code": "IMG-XR-ANKLE",
        "display": "XR Ankle 3 views (local code)",
        "modality": "DX",
        "body_part": "ANKLE",
        "duration": 15,
        "price": "300.00",
    },
    {
        "category": "imaging",
        "code": "IMG-XR-FOOT",
        "display": "XR Foot 3 views (local code)",
        "modality": "DX",
        "body_part": "FOOT",
        "duration": 15,
        "price": "300.00",
    },
    {
        "category": "imaging",
        "code": "IMG-XR-HAND",
        "display": "XR Hand 3 views (local code)",
        "modality": "DX",
        "body_part": "HAND",
        "duration": 15,
        "price": "300.00",
    },
    {
        "category": "imaging",
        "code": "IMG-CT-FOOT",
        "display": "CT Ankle and foot without contrast (local code)",
        "modality": "CT",
        "body_part": "FOOT",
        "duration": 30,
        "price": "1900.00",
    },
    {
        "category": "imaging",
        "code": "IMG-CT-PELVIS",
        "display": "CT Pelvis without contrast (local code)",
        "modality": "CT",
        "body_part": "PELVIS",
        "duration": 30,
        "price": "2100.00",
    },
    {
        "category": "imaging",
        "code": "IMG-MR-SHOULDER",
        "display": "MR Shoulder without contrast (local code)",
        "modality": "MR",
        "body_part": "SHOULDER",
        "duration": 45,
        "price": "3300.00",
    },
    {
        "category": "lab",
        "code": "1988-5",
        "display": "C reactive protein [Mass/volume] in Serum or Plasma",
        "unit": "mg/L",
        "low": "0",
        "high": "5",
        "price": "150.00",
    },
    {
        "category": "lab",
        "code": "4537-7",
        "display": "Erythrocyte sedimentation rate",
        "unit": "mm/h",
        "low": "0",
        "high": "20",
        "price": "80.00",
    },
    {
        "category": "lab",
        "code": "17861-6",
        "display": "Calcium [Mass/volume] in Serum or Plasma",
        "unit": "mg/dL",
        "low": "8.6",
        "high": "10.3",
        "price": "90.00",
    },
    {
        "category": "lab",
        "code": "1989-3",
        "display": "25-hydroxyvitamin D3 [Mass/volume] in Serum or Plasma",
        "unit": "ng/mL",
        "low": "30",
        "high": "100",
        "price": "450.00",
    },
    {
        "category": "lab",
        "code": "718-7",
        "display": "Hemoglobin [Mass/volume] in Blood",
        "unit": "g/dL",
        "low": "12",
        "high": "17.5",
        "price": "70.00",
    },
    {
        "category": "rehab",
        "code": "PT-EVAL",
        "display": "Physiotherapy evaluation",
        "duration": 45,
        "price": "400.00",
    },
]

# 3.21 Units normalisation: convert common alternative units to the catalogue unit.
UNIT_CONVERSIONS: dict[tuple[str, str], Decimal] = {
    ("mg/dL", "mg/L"): Decimal("10"),  # CRP reported in mg/dL
    ("nmol/L", "ng/mL"): Decimal("0.4006"),  # 25-OH vitamin D
    ("mmol/L", "mg/dL"): Decimal("4.008"),  # calcium
    ("g/L", "g/dL"): Decimal("0.1"),  # haemoglobin
}

# Patient-recorded rehab measures (LOINC) for the pain and ROM trends (3.11).
MEASURES = {
    "72514-3": {
        "display": "Pain severity - 0-10 verbal numeric rating [Score] - Reported",
        "unit": "{score}",
        "low": "0",
        "high": "10",
    },
    "ROM-KNEE-FLEX": {
        "display": "Knee flexion range of motion (local code)",
        "unit": "deg",
        "low": "0",
        "high": "150",
    },
}


def catalogue_item(code: str) -> dict[str, Any] | None:
    return next((c for c in CATALOGUE if c["code"] == code), None)


def next_accession(session: Session) -> str:
    year = datetime.now(timezone.utc).strftime("%Y")
    count = (
        session.scalar(
            select(func.count())
            .select_from(ClinicalOrder)
            .where(ClinicalOrder.accession_number.like(f"ACC{year}%"))
        )
        or 0
    )
    return f"ACC{year}{count + 1:06d}"


def record_status(
    session: Session,
    order: ClinicalOrder,
    to: OrderStatus,
    user_id: int,
    note: str | None = None,
) -> None:
    session.add(
        OrderStatusEvent(
            order_id=order.order_id,
            from_status=order.status.value if order.status else None,
            to_status=to.value,
            changed_by=user_id,
            note=note,
        )
    )
    order.status = to


def _order_dict(order: ClinicalOrder) -> dict[str, Any]:
    ordering = order.__dict__.get("_ordering_staff")
    return {
        "placer": f"ORD{order.order_id}",
        "filler": order.accession_number,
        "code": order.code,
        "name": order.display,
        "coding_system": "LN" if order.code_system == "LOINC" else "L",
        "accession": order.accession_number,
        "section": {"imaging": "RAD", "lab": "LAB", "rehab": "PT"}[
            order.category.value
        ],
        "priority": {"routine": "R", "urgent": "A", "stat": "S"}[order.priority.value],
        "indication": order.indication,
        "requested_at": order.ordered_at,
        "provider_id": order.ordered_by,
        "provider_name": ordering.full_name if ordering is not None else "",
        "status": {
            "requested": "SC",
            "scheduled": "SC",
            "arrived": "IP",
            "in_progress": "IP",
            "completed": "CM",
            "reported": "CM",
            "cancelled": "CA",
        }[order.status.value],
    }


def create_order(
    session: Session,
    *,
    patient: Patient,
    staff: Staff,
    user_id: int,
    code: str,
    priority: str,
    indication: str | None,
    encounter_id: int | None,
) -> ClinicalOrder:
    item = catalogue_item(code)
    if item is None:
        raise ApiError(
            422, "value", "Unknown order code; choose one from the catalogue."
        )
    try:
        prio = OrderPriority(priority or "routine")
    except ValueError as exc:
        raise ApiError(
            422, "value", "priority must be routine, urgent or stat."
        ) from exc
    category = OrderCategory(item["category"])
    order = ClinicalOrder(
        patient_id=patient.patient_id,
        encounter_id=encounter_id,
        category=category,
        code=code,
        code_system="LOCAL" if code.startswith(("PT-", "IMG-")) else "LOINC",
        display=item["display"],
        priority=prio,
        status=OrderStatus.requested,
        indication=(indication or "").strip() or None,
        ordered_by=staff.staff_id,
        modality=item.get("modality"),
        body_part=item.get("body_part"),
        duration_minutes=item.get("duration"),
        price=Decimal(item["price"]),
    )
    if category is OrderCategory.imaging:
        order.accession_number = next_accession(session)
    session.add(order)
    session.flush()
    session.add(
        OrderStatusEvent(
            order_id=order.order_id,
            from_status=None,
            to_status="requested",
            changed_by=user_id,
        )
    )
    order.__dict__["_ordering_staff"] = staff
    emit(
        session,
        builders.orm(patient, _order_dict(order), control="NW"),
        patient_id=patient.patient_id,
        trigger=f"order:{order.order_id}",
    )
    return order


def transition(
    session: Session,
    order: ClinicalOrder,
    to_value: str,
    *,
    user_id: int,
    actor_staff: Staff | None,
    payload: dict[str, Any],
) -> ClinicalOrder:
    try:
        to = OrderStatus(to_value)
    except ValueError as exc:
        raise ApiError(422, "value", "Unknown status.") from exc
    allowed = TRANSITIONS[order.category].get(order.status, set())
    if to not in allowed:
        raise ApiError(
            409,
            "invalid_transition",
            f"An order that is {order.status.value} cannot become {to.value}.",
        )
    if to is OrderStatus.reported:
        raise ApiError(
            409,
            "invalid_transition",
            "An order becomes reported when its report or results are signed.",
        )
    if to is OrderStatus.scheduled:
        when = payload.get("scheduled_at")
        if not isinstance(when, str):
            raise ApiError(422, "value", "scheduled_at is required to schedule.")
        try:
            order.scheduled_at = datetime.fromisoformat(when.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ApiError(
                422, "value", "scheduled_at must be an ISO date-time."
            ) from exc
        if isinstance(payload.get("device"), str):
            order.device = payload["device"].strip()[:60] or None
        rad = payload.get("radiologist_id")
        if rad is not None:
            radiologist = session.get(Staff, int(rad))
            if (
                radiologist is None
                or radiologist.staff_type is not StaffType.radiologist
            ):
                raise ApiError(422, "value", "radiologist_id must be a radiologist.")
            order.radiologist_id = radiologist.staff_id
    if (
        to is OrderStatus.in_progress
        and actor_staff is not None
        and order.category is OrderCategory.imaging
    ):
        order.technologist_id = actor_staff.staff_id
    if to is OrderStatus.cancelled:
        reason = payload.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ApiError(422, "value", "Give a reason for the cancellation.")
        order.cancel_reason = reason.strip()[:255]
    record_status(
        session,
        order,
        to,
        user_id,
        payload.get("note") if isinstance(payload.get("note"), str) else None,
    )
    session.flush()
    if to in (OrderStatus.cancelled, OrderStatus.scheduled):
        patient = session.get(Patient, order.patient_id)
        emit(
            session,
            builders.orm(
                patient,
                _order_dict(order),
                control="CA" if to is OrderStatus.cancelled else "SC",
            ),
            patient_id=order.patient_id,
            trigger=f"order:{order.order_id}",
        )
    return order


def link_scan_by_accession(
    session: Session, scan: Scan, accession: str | None, user_id: int
) -> ClinicalOrder | None:
    """PACS broker step (4.32): a study whose AccessionNumber matches an order
    completes it."""
    if not accession:
        return None
    order = session.scalar(
        select(ClinicalOrder).where(ClinicalOrder.accession_number == accession)
    )
    if (
        order is None
        or order.patient_id != scan.patient_id
        or order.status is OrderStatus.cancelled
    ):
        return None
    if order.status is OrderStatus.reported:
        # Images that arrive after the report still belong to the order.
        if order.scan_id is not None:
            return None
        order.scan_id = scan.scan_id
        return order
    order.scan_id = scan.scan_id
    if order.status is not OrderStatus.completed:
        record_status(
            session, order, OrderStatus.completed, user_id, "Images received in PACS"
        )
    return order


def normalise(
    value: Decimal, unit: str | None, target_unit: str | None
) -> tuple[Decimal, str | None, bool]:
    if not unit or not target_unit or unit == target_unit:
        return value, target_unit or unit, False
    factor = UNIT_CONVERSIONS.get((unit, target_unit))
    if factor is None:
        raise ApiError(422, "value", f"Cannot convert {unit} to {target_unit}.")
    return (value * factor).quantize(Decimal("0.01")), target_unit, True


def add_result(
    session: Session,
    *,
    order: ClinicalOrder,
    user_id: int,
    value: Any,
    unit: str | None,
    source: str | None,
    final: bool,
) -> Observation:
    if order.category is not OrderCategory.lab:
        raise ApiError(
            409,
            "conflict",
            "Numeric results belong to lab orders; imaging uses a radiology report.",
        )
    if order.status not in (
        OrderStatus.in_progress,
        OrderStatus.completed,
        OrderStatus.reported,
    ):
        raise ApiError(
            409,
            "invalid_transition",
            "Record results after the specimen is being processed.",
        )
    item = catalogue_item(order.code) or {}
    try:
        raw = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ApiError(422, "value", "value must be a number.") from exc
    number, normalised_unit, converted = normalise(raw, unit, item.get("unit"))
    low = Decimal(item["low"]) if item.get("low") else None
    high = Decimal(item["high"]) if item.get("high") else None
    flag = (
        "H"
        if high is not None and number > high
        else "L" if low is not None and number < low else "N"
    )
    obs = Observation(
        patient_id=order.patient_id,
        order_id=order.order_id,
        loinc_code=order.code,
        display=order.display,
        value_numeric=number,
        unit=normalised_unit,
        reference_low=low,
        reference_high=high,
        flag=flag,
        status=ObservationStatus.final if final else ObservationStatus.preliminary,
        source=(source or "HCIS_LIS")[:60],
        original_value=str(raw) if converted else None,
        original_unit=unit if converted else None,
        recorded_by=user_id,
    )
    session.add(obs)
    if order.status is OrderStatus.in_progress:
        record_status(session, order, OrderStatus.completed, user_id)
    if final and order.status is not OrderStatus.reported:
        record_status(session, order, OrderStatus.reported, user_id, "Final result")
    session.flush()
    if final:
        patient = session.get(Patient, order.patient_id)
        emit(
            session,
            builders.oru(
                patient,
                {
                    "placer": f"ORD{order.order_id}",
                    "code": order.code,
                    "name": order.display,
                    "coding_system": "LN",
                    "section": "LAB",
                },
                [
                    {
                        "type": "NM",
                        "code": order.code,
                        "name": order.display,
                        "coding_system": "LN",
                        "value": str(number),
                        "units": normalised_unit,
                        "range": (
                            f"{low}-{high}"
                            if low is not None and high is not None
                            else None
                        ),
                        "flag": flag,
                    }
                ],
            ),
            patient_id=order.patient_id,
            trigger=f"order:{order.order_id}",
        )
    return obs


def save_report(
    session: Session,
    *,
    order: ClinicalOrder,
    staff: Staff,
    fields: dict[str, Any],
    sign: bool,
    user_id: int,
) -> RadiologyReport:
    if order.category is not OrderCategory.imaging:
        raise ApiError(409, "conflict", "Only imaging orders have radiology reports.")
    if order.status not in (OrderStatus.completed, OrderStatus.reported):
        raise ApiError(
            409,
            "invalid_transition",
            "Report the study after the images are acquired (completed).",
        )
    if staff.staff_type is not StaffType.radiologist and (
        sign or staff.staff_type is not StaffType.doctor
    ):
        raise ApiError(
            403,
            "forbidden",
            "Only a radiologist can sign; doctors may draft a preliminary report.",
        )
    findings = (fields.get("findings") or "").strip()
    impression = (fields.get("impression") or "").strip()
    if not findings or not impression:
        raise ApiError(422, "value", "Findings and impression are required.")
    report = session.scalar(
        select(RadiologyReport).where(RadiologyReport.order_id == order.order_id)
    )
    if report is None:
        report = RadiologyReport(
            order_id=order.order_id,
            author_id=staff.staff_id,
            findings=findings,
            impression=impression,
            # Set here, not only by the server default: a report signed on its
            # first save must become "final", not "amended".
            status=ReportStatus.preliminary,
        )
        session.add(report)
    elif report.status is not ReportStatus.preliminary and not sign:
        raise ApiError(
            409, "conflict", "A signed report can only be amended with a new signature."
        )
    report.indication = (
        fields.get("indication") or order.indication or ""
    ).strip() or None
    report.technique = (fields.get("technique") or "").strip() or None
    report.findings = findings
    report.impression = impression
    if sign:
        report.status = (
            ReportStatus.amended
            if report.status is not ReportStatus.preliminary
            else ReportStatus.final
        )
        report.signed_by = staff.staff_id
        report.signed_at = datetime.now(timezone.utc)
        if order.status is not OrderStatus.reported:
            record_status(
                session, order, OrderStatus.reported, user_id, "Report signed"
            )
    session.flush()
    if sign:
        patient = session.get(Patient, order.patient_id)
        status = "C" if report.status is ReportStatus.amended else "F"
        emit(
            session,
            builders.oru(
                patient,
                {
                    "placer": f"ORD{order.order_id}",
                    "filler": order.accession_number,
                    "code": order.code,
                    "name": order.display,
                    "coding_system": "LN",
                    "accession": order.accession_number,
                    "section": "RAD",
                    "interpreter": staff.full_name,
                },
                [
                    {
                        "type": "TX",
                        "code": "18785-6",
                        "name": "Radiology Reason for study",
                        "coding_system": "LN",
                        "value": report.indication or "",
                    },
                    {
                        "type": "TX",
                        "code": "55111-9",
                        "name": "Current imaging procedure descriptions",
                        "coding_system": "LN",
                        "value": report.technique or "",
                    },
                    {
                        "type": "TX",
                        "code": "59776-5",
                        "name": "Procedure findings",
                        "coding_system": "LN",
                        "value": report.findings,
                    },
                    {
                        "type": "TX",
                        "code": "19005-8",
                        "name": "Radiology Imaging study [Impression]",
                        "coding_system": "LN",
                        "value": report.impression,
                    },
                ],
                status=status,
            ),
            patient_id=order.patient_id,
            trigger=f"order:{order.order_id}",
        )
    return report


def ris_dashboard(session: Session) -> dict[str, Any]:
    """4.15-4.20: volumes, cancellations, revenue per device, turnaround."""
    imaging = select(ClinicalOrder).where(
        ClinicalOrder.category == OrderCategory.imaging
    )
    orders = list(session.scalars(imaging))
    by_status: dict[str, int] = {}
    revenue: dict[str, Decimal] = {}
    for o in orders:
        by_status[o.status.value] = by_status.get(o.status.value, 0) + 1
        if o.status in (OrderStatus.completed, OrderStatus.reported):
            device = o.device or o.modality or "unassigned"
            revenue[device] = revenue.get(device, Decimal("0")) + (
                o.price or Decimal("0")
            )
    events = list(
        session.scalars(select(OrderStatusEvent).order_by(OrderStatusEvent.changed_at))
    )
    first: dict[tuple[int, str], datetime] = {}
    for e in events:
        first.setdefault((e.order_id, e.to_status), e.changed_at)
    turnaround = []
    for o in orders:
        start = first.get((o.order_id, "requested"))
        end = first.get((o.order_id, "reported"))
        if start and end:
            turnaround.append((end - start).total_seconds() / 3600)
    by_modality: dict[str, int] = {}
    for o in orders:
        by_modality[o.modality or "?"] = by_modality.get(o.modality or "?", 0) + 1
    return {
        "total": len(orders),
        "by_status": by_status,
        "by_modality": by_modality,
        "revenue_by_device": {k: float(v) for k, v in revenue.items()},
        "mean_turnaround_hours": (
            round(sum(turnaround) / len(turnaround), 2) if turnaround else None
        ),
        "reported_count": len(turnaround),
    }
