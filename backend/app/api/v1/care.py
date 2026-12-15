"""Access log (3.20), clinical reminders (3.10), insurance (2.14, 4.4), FHIR import
(2.18)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from flask import Blueprint, Response, jsonify, request
from sqlalchemy import desc, func, select

from app.api.v1.clinical import patient_or_404, payload, row, staff_actor, text
from app.auth import current_actor, load_actor, require_roles
from app.errors import ApiError
from app.extensions import db
from app.models import (
    ActiveStatus,
    Allergy,
    Appointment,
    AppointmentStatus,
    AuditLog,
    ClinicalOrder,
    CodingStatus,
    Consent,
    EncounterDiagnosis,
    Icd10Code,
    InsuranceCoverage,
    Invoice,
    InvoiceStatus,
    Observation,
    ObservationStatus,
    OrderStatus,
    Problem,
    ProblemStatus,
    Severity,
    User,
    UserRole,
)
from app.utils.common import audit

care_bp = Blueprint("care", __name__)
care_bp.before_request(load_actor)


# ---- 3.20 access log


@care_bp.get("/audit")
@require_roles(UserRole.admin)
def access_log() -> Response:
    statement = select(AuditLog, User.email).join(
        User, AuditLog.user_id == User.user_id, isouter=True
    )
    args = request.args
    if args.get("user_id", "").isdigit():
        statement = statement.where(AuditLog.user_id == int(args["user_id"]))
    if args.get("action"):
        statement = statement.where(AuditLog.action.ilike(f"{args['action']}%"))
    if args.get("resource"):
        statement = statement.where(AuditLog.resource.ilike(f"%{args['resource']}%"))
    for key, op in (("from", "__ge__"), ("to", "__lt__")):
        if args.get(key):
            try:
                day = date.fromisoformat(args[key]) + (
                    timedelta(days=1) if key == "to" else timedelta()
                )
            except ValueError as exc:
                raise ApiError(
                    422, "value", f"{key} must be a date (YYYY-MM-DD)."
                ) from exc
            statement = statement.where(
                getattr(AuditLog.created_at, op)(
                    datetime.combine(day, datetime.min.time(), timezone.utc)
                )
            )
    page = max(int(args.get("page", 1) or 1), 1)
    total = db.session.scalar(select(func.count()).select_from(statement.subquery()))
    rows = db.session.execute(
        statement.order_by(desc(AuditLog.created_at), desc(AuditLog.log_id))
        .limit(50)
        .offset((page - 1) * 50)
    ).all()
    audit(db.session, "audit.view", "audit_log")
    db.session.commit()
    return jsonify(
        {
            "total": total,
            "page": page,
            "items": [row(log) | {"email": email} for log, email in rows],
        }
    )


# ---- 3.10 clinical reminders ----


def reminders_for(patient_id: int, *, for_staff: bool) -> list[dict[str, str]]:
    """Rule-based reminders, computed on read (no stored state to go stale)."""
    now = datetime.now(timezone.utc)
    out: list[dict[str, str]] = []

    def add(kind: str, level: str, message: str) -> None:
        out.append({"kind": kind, "level": level, "message": message})

    for order in db.session.scalars(
        select(ClinicalOrder).where(
            ClinicalOrder.patient_id == patient_id,
            ClinicalOrder.status == OrderStatus.requested,
        )
    ):
        age = now - order.ordered_at.replace(
            tzinfo=order.ordered_at.tzinfo or timezone.utc
        )
        if age > timedelta(hours=48):
            add(
                "order",
                "warning",
                (
                    f"{order.display} was ordered {age.days} "
                    "days ago and is not scheduled yet."
                ),
            )

    since = now - timedelta(days=30)
    for obs in db.session.scalars(
        select(Observation).where(
            Observation.patient_id == patient_id,
            Observation.order_id.is_not(None),
            Observation.flag.in_(["H", "L"]),
            Observation.status == ObservationStatus.final,
            Observation.observed_at >= since,
        )
    ):
        add(
            "result",
            "alert",
            (
                f"Abnormal result: {obs.display} {obs.value_numeric} "
                f"{obs.unit or ''} ({'high' if obs.flag == 'H' else 'low'})."
            ),
        )

    pain = list(
        db.session.scalars(
            select(Observation.value_numeric)
            .where(
                Observation.patient_id == patient_id,
                Observation.loinc_code == "72514-3",
            )
            .order_by(desc(Observation.observed_at))
            .limit(3)
        )
    )
    if pain and pain[0] is not None and pain[0] >= 7:
        add(
            "pain",
            "alert",
            (
                f"Latest pain score is {pain[0]:.0f}/10: "
                "review analgesia and the rehab plan."
            ),
        )
    elif (
        len(pain) == 3
        and pain[0] is not None
        and pain[1] is not None
        and pain[2] is not None
        and pain[0] > pain[1] > pain[2]
    ):
        add("pain", "warning", "Pain scores are rising over the last three readings.")

    active_problems = db.session.scalar(
        select(func.count())
        .select_from(Problem)
        .where(Problem.patient_id == patient_id, Problem.status == ProblemStatus.active)
    )
    upcoming = db.session.scalar(
        select(func.count())
        .select_from(Appointment)
        .where(
            Appointment.patient_id == patient_id,
            Appointment.status == AppointmentStatus.booked,
            Appointment.start_time >= now,
        )
    )
    if active_problems and not upcoming:
        add(
            "follow_up",
            "info",
            "Active problems but no follow-up appointment is booked.",
        )

    severe = db.session.scalars(
        select(Allergy.substance).where(
            Allergy.patient_id == patient_id,
            Allergy.status == ActiveStatus.active,
            Allergy.severity == Severity.severe,
        )
    ).all()
    if severe and for_staff:
        add(
            "allergy",
            "alert",
            (
                f"Severe allergy: {', '.join(severe)}. Check "
                "before prescribing or contrast imaging."
            ),
        )

    overdue = db.session.scalars(
        select(Invoice).where(
            Invoice.patient_id == patient_id,
            Invoice.status.in_([InvoiceStatus.unpaid, InvoiceStatus.partial]),
            Invoice.due_date < now.date(),
        )
    ).all()
    for bill in overdue:
        add(
            "billing",
            "warning",
            f"Invoice #{bill.invoice_id} was due on {bill.due_date.isoformat()}.",
        )

    if for_staff:
        pending = db.session.scalar(
            select(func.count())
            .select_from(EncounterDiagnosis)
            .where(
                EncounterDiagnosis.patient_id == patient_id,
                EncounterDiagnosis.coding_status != CodingStatus.confirmed,
            )
        )
        if pending:
            add(
                "coding",
                "warning",
                (
                    f"{pending} diagnosis awaiting ICD-10 "
                    "confirmation (linked charges are on hold)."
                ),
            )
        if not db.session.scalar(
            select(func.count())
            .select_from(Consent)
            .where(Consent.patient_id == patient_id)
        ):
            add(
                "consent",
                "info",
                "Consent for data sharing and portal results has not been recorded.",
            )
    return out


@care_bp.get("/patients/<int:patient_id>/reminders")
def reminders(patient_id: int) -> Response:
    patient_or_404(patient_id)
    return jsonify(reminders_for(patient_id, for_staff=not current_actor().is_patient))


# ---- 2.14 / 4.4 insurance


def coverage_dict(c: InsuranceCoverage) -> dict[str, Any]:
    return row(c)


@care_bp.get("/patients/<int:patient_id>/coverages")
def list_coverages(patient_id: int) -> Response:
    patient_or_404(patient_id)
    items = db.session.scalars(
        select(InsuranceCoverage)
        .where(InsuranceCoverage.patient_id == patient_id)
        .order_by(desc(InsuranceCoverage.valid_from))
    )
    return jsonify([coverage_dict(c) for c in items])


@care_bp.post("/patients/<int:patient_id>/coverages")
@require_roles(UserRole.admin, UserRole.staff)
def add_coverage(patient_id: int) -> tuple[Response, int]:
    patient_or_404(patient_id)
    data = payload()
    try:
        percent = Decimal(str(data.get("coverage_percent")))
    except (InvalidOperation, ValueError) as exc:
        raise ApiError(422, "value", "coverage_percent must be a number.") from exc
    if not Decimal("0") <= percent <= Decimal("100"):
        raise ApiError(422, "value", "coverage_percent must be between 0 and 100.")
    try:
        valid_from = date.fromisoformat(
            str(data.get("valid_from") or date.today().isoformat())
        )
        valid_to = (
            date.fromisoformat(str(data["valid_to"])) if data.get("valid_to") else None
        )
    except ValueError as exc:
        raise ApiError(422, "value", "Dates must be YYYY-MM-DD.") from exc
    if valid_to and valid_to < valid_from:
        raise ApiError(422, "value", "valid_to must be on or after valid_from.")
    coverage = InsuranceCoverage(
        patient_id=patient_id,
        payer_name=text(data, "payer_name", 120, required=True),
        member_id=text(data, "member_id", 40, required=True),
        plan_name=text(data, "plan_name", 80),
        coverage_percent=percent,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    db.session.add(coverage)
    db.session.flush()
    audit(db.session, "coverage.create", f"patient/{patient_id}")
    db.session.commit()
    return jsonify(coverage_dict(coverage)), 201


@care_bp.patch("/coverages/<int:coverage_id>")
@require_roles(UserRole.admin, UserRole.staff)
def update_coverage(coverage_id: int) -> Response:
    coverage = db.session.get(InsuranceCoverage, coverage_id)
    if coverage is None:
        raise ApiError(404, "not_found", "Coverage not found.")
    active = payload().get("active")
    if not isinstance(active, bool):
        raise ApiError(422, "value", "active must be true or false.")
    coverage.active = active
    audit(db.session, "coverage.update", f"coverage/{coverage_id}")
    db.session.commit()
    return jsonify(coverage_dict(coverage))


# ---- 2.18 external FHIR Bundle import ----


def _concept_text(concept: Any) -> str:
    if not isinstance(concept, dict):
        return ""
    if concept.get("text"):
        return str(concept["text"])
    for coding in concept.get("coding") or []:
        if isinstance(coding, dict) and (coding.get("display") or coding.get("code")):
            return str(coding.get("display") or coding.get("code"))
    return ""


def _coding(concept: Any, system: str) -> str | None:
    for coding in (
        (concept or {}).get("coding") or [] if isinstance(concept, dict) else []
    ):
        if (
            isinstance(coding, dict)
            and coding.get("system") == system
            and coding.get("code")
        ):
            return str(coding["code"])
    return None


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


@care_bp.post("/patients/<int:patient_id>/import/fhir-bundle")
def import_bundle(patient_id: int) -> tuple[Response, int]:
    """Import allergies, conditions and observations from another system's Bundle.

    The patient is chosen by the clinician; a Patient resource in the Bundle must
    agree on birth date (a safety check against importing the wrong record). Every
    imported row keeps the Bundle's source system.
    """
    patient = patient_or_404(patient_id, allow_patient=False)
    staff = staff_actor()
    bundle = payload()
    if bundle.get("resourceType") != "Bundle" or bundle.get("type") not in (
        "collection",
        "transaction",
        "document",
        "searchset",
    ):
        raise ApiError(
            422,
            "value",
            "Send a FHIR Bundle (collection, transaction, document or searchset).",
        )
    entries = [
        e["resource"]
        for e in bundle.get("entry") or []
        if isinstance(e, dict) and isinstance(e.get("resource"), dict)
    ]
    if not entries:
        raise ApiError(422, "value", "The Bundle has no resources.")
    source = (
        (bundle.get("meta") or {}).get("source")
        or (bundle.get("identifier") or {}).get("system")
        or "external FHIR Bundle"
    )
    source = f"FHIR:{str(source)[:110]}"
    for resource in entries:
        if (
            resource.get("resourceType") == "Patient"
            and resource.get("birthDate")
            and resource["birthDate"] != patient.birth_date.isoformat()
        ):
            raise ApiError(
                409,
                "identity_mismatch",
                (
                    "The Bundle's Patient has a different birth "
                    "date: check you chose the right patient."
                ),
            )

    counts = {"AllergyIntolerance": 0, "Condition": 0, "Observation": 0}
    skipped: list[str] = []
    user_id = current_actor().user_id
    for resource in entries:
        kind = resource.get("resourceType")
        if kind == "Patient":
            continue
        if kind == "AllergyIntolerance":
            substance = _concept_text(resource.get("code"))
            if not substance:
                skipped.append("AllergyIntolerance without a code")
                continue
            reaction = None
            for r in resource.get("reaction") or []:
                for m in r.get("manifestation") or []:
                    reaction = _concept_text(m) or reaction
            criticality = resource.get("criticality")
            db.session.add(
                Allergy(
                    patient_id=patient_id,
                    substance=substance[:150],
                    reaction=(reaction or None) and reaction[:255],
                    severity=(
                        Severity.severe
                        if criticality == "high"
                        else (
                            Severity.mild if criticality == "low" else Severity.moderate
                        )
                    ),
                    source=source,
                    recorded_by=user_id,
                )
            )
        elif kind == "Condition":
            description = _concept_text(resource.get("code"))
            if not description:
                skipped.append("Condition without a code")
                continue
            icd = _coding(resource.get("code"), "http://hl7.org/fhir/sid/icd-10")
            if icd and db.session.get(Icd10Code, icd) is None:
                icd = None
            clinical = (
                _coding(
                    resource.get("clinicalStatus"),
                    "http://terminology.hl7.org/CodeSystem/condition-clinical",
                )
                or "active"
            )
            onset = _when(resource.get("onsetDateTime"))
            db.session.add(
                Problem(
                    patient_id=patient_id,
                    description=description[:255],
                    icd10_code=icd,
                    status={
                        "active": ProblemStatus.active,
                        "resolved": ProblemStatus.resolved,
                    }.get(clinical, ProblemStatus.historical),
                    onset_date=onset.date() if onset else None,
                    source=source,
                    recorded_by=staff.staff_id,
                )
            )
        elif kind == "Observation":
            loinc = _coding(resource.get("code"), "http://loinc.org")
            quantity = resource.get("valueQuantity") or {}
            if not loinc or "value" not in quantity:
                skipped.append("Observation without a LOINC code and valueQuantity")
                continue
            try:
                value = Decimal(str(quantity["value"]))
            except (InvalidOperation, ValueError):
                skipped.append(f"Observation {loinc} with a non-numeric value")
                continue
            ranges = (resource.get("referenceRange") or [{}])[0]
            low = (ranges.get("low") or {}).get("value")
            high = (ranges.get("high") or {}).get("value")
            flag = None
            if high is not None and value > Decimal(str(high)):
                flag = "H"
            elif low is not None and value < Decimal(str(low)):
                flag = "L"
            elif low is not None or high is not None:
                flag = "N"
            obs = Observation(
                patient_id=patient_id,
                loinc_code=loinc,
                display=_concept_text(resource.get("code"))[:255] or loinc,
                value_numeric=value,
                unit=(quantity.get("unit") or quantity.get("code") or None),
                reference_low=Decimal(str(low)) if low is not None else None,
                reference_high=Decimal(str(high)) if high is not None else None,
                flag=flag,
                status=(
                    ObservationStatus.final
                    if resource.get("status") in ("final", "amended", "corrected")
                    else ObservationStatus.preliminary
                ),
                source=source[:60],
                recorded_by=user_id,
            )
            when = _when(resource.get("effectiveDateTime"))
            if when:
                obs.observed_at = when
            db.session.add(obs)
        else:
            skipped.append(f"{kind or 'unknown'} is not imported")
            continue
        counts[kind] += 1
    audit(db.session, "fhir.import", f"patient/{patient_id}")
    db.session.commit()
    return jsonify({"source": source, "imported": counts, "skipped": skipped}), 201
