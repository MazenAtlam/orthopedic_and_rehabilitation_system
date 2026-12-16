"""Clinical record, encounters, orders/RIS, results, reports and coding routes."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import desc, select

from app.auth import current_actor, load_actor, require_patient_access, require_roles
from app.errors import ApiError
from app.extensions import db
from app.models import (
    ActiveStatus,
    Allergy,
    ClinicalNote,
    ClinicalOrder,
    CodingStatus,
    Consent,
    ConsentScope,
    DiagnosisIcd10,
    Encounter,
    EncounterDiagnosis,
    EncounterEvent,
    Icd10Code,
    Observation,
    OrderCategory,
    OrderStatus,
    OrderStatusEvent,
    Patient,
    Problem,
    ProblemStatus,
    RadiologyReport,
    ReleaseStatus,
    ReportStatus,
    Severity,
    Staff,
    StaffType,
    TerminologyRelease,
    UserRole,
)
from app.services import orders as order_service
from app.services import patient_record, terminology
from app.utils.common import audit

clinical_bp = Blueprint("clinical", __name__)
clinical_bp.before_request(load_actor)


# ---- helpers


def row(obj: Any, *, exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for column in obj.__table__.columns:
        if column.key in exclude:
            continue
        value = getattr(obj, column.key)
        if isinstance(value, Enum):
            value = value.value
        elif isinstance(value, Decimal):
            value = float(value)
        elif isinstance(value, (datetime, date)):
            value = value.isoformat()
        out[column.key] = value
    return out


def payload() -> dict[str, Any]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(422, "value", "Send a JSON object.")
    return data


def text(
    data: dict[str, Any], key: str, maximum: int, *, required: bool = False
) -> str | None:
    value = data.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ApiError(422, "value", f"{key} is required.")
        return None
    if not isinstance(value, str):
        raise ApiError(422, "value", f"{key} must be text.")
    value = value.strip()
    if len(value) > maximum:
        raise ApiError(422, "value", f"{key} must be at most {maximum} characters.")
    return value


def parse_date(value: Any, key: str) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ApiError(422, "value", f"{key} must be a date (YYYY-MM-DD).") from exc


def patient_or_404(patient_id: int, *, allow_patient: bool = True) -> Patient:
    require_patient_access(patient_id, allow_staff=True, allow_admin=True)
    actor = current_actor()
    if actor.is_patient and not allow_patient:
        raise ApiError(403, "forbidden", "Clinical staff access is required.")
    patient = db.session.get(Patient, patient_id)
    if patient is None:
        raise ApiError(404, "not_found", "Patient not found.")
    return patient


def staff_actor() -> Staff:
    actor = current_actor()
    if not actor.is_staff:
        raise ApiError(403, "forbidden", "Clinical staff access is required.")
    staff = db.session.get(Staff, actor.staff_id)
    assert staff is not None
    return staff


def enum_value(enum: type[Enum], value: Any, key: str) -> Any:
    try:
        return enum(value)
    except ValueError as exc:
        choices = ", ".join(e.value for e in enum)  # type: ignore[attr-defined]
        raise ApiError(422, "value", f"{key} must be one of: {choices}.") from exc


# ---- allergies, problems, notes, consent ----


@clinical_bp.get("/patients/<int:patient_id>/allergies")
def list_allergies(patient_id: int) -> Response:
    patient_or_404(patient_id)
    items = db.session.scalars(
        select(Allergy)
        .where(Allergy.patient_id == patient_id)
        .order_by(desc(Allergy.recorded_at))
    )
    return jsonify([row(a) for a in items])


@clinical_bp.post("/patients/<int:patient_id>/allergies")
def add_allergy(patient_id: int) -> tuple[Response, int]:
    patient_or_404(patient_id)
    data = payload()
    actor = current_actor()
    allergy = Allergy(
        patient_id=patient_id,
        substance=text(data, "substance", 150, required=True),
        reaction=text(data, "reaction", 255),
        severity=enum_value(Severity, data.get("severity", "moderate"), "severity"),
        patient_reported=actor.is_patient,
        recorded_by=actor.user_id,
    )
    db.session.add(allergy)
    db.session.flush()
    audit(db.session, "allergy.create", f"patient/{patient_id}")
    db.session.commit()
    return jsonify(row(allergy)), 201


@clinical_bp.patch("/allergies/<int:allergy_id>")
def update_allergy(allergy_id: int) -> Response:
    allergy = db.session.get(Allergy, allergy_id)
    if allergy is None:
        raise ApiError(404, "not_found", "Allergy not found.")
    patient_or_404(allergy.patient_id, allow_patient=False)
    allergy.status = enum_value(ActiveStatus, payload().get("status"), "status")
    audit(db.session, "allergy.update", f"allergy/{allergy_id}")
    db.session.commit()
    return jsonify(row(allergy))


@clinical_bp.get("/patients/<int:patient_id>/problems")
def list_problems(patient_id: int) -> Response:
    patient_or_404(patient_id)
    items = db.session.scalars(
        select(Problem)
        .where(Problem.patient_id == patient_id)
        .order_by(Problem.status, desc(Problem.recorded_at))
    )
    return jsonify([row(p) for p in items])


@clinical_bp.post("/patients/<int:patient_id>/problems")
def add_problem(patient_id: int) -> tuple[Response, int]:
    patient_or_404(patient_id, allow_patient=False)
    staff = staff_actor()
    data = payload()
    code = text(data, "icd10_code", 10)
    if code and db.session.get(Icd10Code, code) is None:
        raise ApiError(422, "value", "Unknown ICD-10 code.")
    problem = Problem(
        patient_id=patient_id,
        description=text(data, "description", 255, required=True),
        icd10_code=code,
        status=enum_value(ProblemStatus, data.get("status", "active"), "status"),
        onset_date=parse_date(data.get("onset_date"), "onset_date"),
        recorded_by=staff.staff_id,
    )
    db.session.add(problem)
    db.session.flush()
    audit(db.session, "problem.create", f"patient/{patient_id}")
    db.session.commit()
    return jsonify(row(problem)), 201


@clinical_bp.patch("/problems/<int:problem_id>")
def update_problem(problem_id: int) -> Response:
    problem = db.session.get(Problem, problem_id)
    if problem is None:
        raise ApiError(404, "not_found", "Problem not found.")
    patient_or_404(problem.patient_id, allow_patient=False)
    staff_actor()
    data = payload()
    problem.status = enum_value(ProblemStatus, data.get("status"), "status")
    if problem.status is ProblemStatus.resolved:
        problem.resolved_date = (
            parse_date(data.get("resolved_date"), "resolved_date") or date.today()
        )
    audit(db.session, "problem.update", f"problem/{problem_id}")
    db.session.commit()
    return jsonify(row(problem))


@clinical_bp.get("/patients/<int:patient_id>/notes")
def list_notes(patient_id: int) -> Response:
    patient_or_404(patient_id)
    items = db.session.execute(
        select(ClinicalNote, Staff.full_name)
        .join(Staff, ClinicalNote.author_id == Staff.staff_id)
        .where(ClinicalNote.patient_id == patient_id)
        .order_by(desc(ClinicalNote.created_at))
    ).all()
    return jsonify([row(n) | {"author_name": name} for n, name in items])


@clinical_bp.post("/patients/<int:patient_id>/notes")
def add_note(patient_id: int) -> tuple[Response, int]:
    patient_or_404(patient_id, allow_patient=False)
    staff = staff_actor()
    data = payload()
    parts = {
        k: text(data, k, 5000)
        for k in ("subjective", "objective", "assessment", "plan")
    }
    if not any(parts.values()):
        raise ApiError(422, "value", "Write at least one SOAP section.")
    amends = data.get("amends_note_id")
    if amends is not None:
        original = db.session.get(ClinicalNote, int(amends))
        if original is None or original.patient_id != patient_id:
            raise ApiError(
                422, "value", "amends_note_id must be a note of this patient."
            )
    note = ClinicalNote(
        patient_id=patient_id,
        encounter_id=data.get("encounter_id"),
        author_id=staff.staff_id,
        amends_note_id=amends,
        **parts,
    )
    db.session.add(note)
    db.session.flush()
    audit(db.session, "note.create", f"patient/{patient_id}")
    db.session.commit()
    return jsonify(row(note) | {"author_name": staff.full_name}), 201


def consent_state(patient_id: int) -> dict[str, Any]:
    latest: dict[str, Any] = {scope.value: None for scope in ConsentScope}
    for c in db.session.scalars(
        select(Consent)
        .where(Consent.patient_id == patient_id)
        .order_by(Consent.recorded_at, Consent.consent_id)
    ):
        latest[c.scope.value] = {
            "granted": c.granted,
            "recorded_at": c.recorded_at.isoformat(),
        }
    return latest


@clinical_bp.get("/patients/<int:patient_id>/consents")
def get_consents(patient_id: int) -> Response:
    patient_or_404(patient_id)
    history = db.session.scalars(
        select(Consent)
        .where(Consent.patient_id == patient_id)
        .order_by(desc(Consent.recorded_at))
    )
    return jsonify(
        {"current": consent_state(patient_id), "history": [row(c) for c in history]}
    )


@clinical_bp.post("/patients/<int:patient_id>/consents")
def set_consent(patient_id: int) -> tuple[Response, int]:
    patient_or_404(patient_id)
    data = payload()
    if not isinstance(data.get("granted"), bool):
        raise ApiError(422, "value", "granted must be true or false.")
    consent = Consent(
        patient_id=patient_id,
        scope=enum_value(ConsentScope, data.get("scope"), "scope"),
        granted=data["granted"],
        recorded_by=current_actor().user_id,
    )
    db.session.add(consent)
    audit(
        db.session,
        "consent." + ("grant" if consent.granted else "withdraw"),
        f"patient/{patient_id}",
    )
    db.session.commit()
    return jsonify(consent_state(patient_id)), 201


# ---- encounters (ADT)


@clinical_bp.get("/patients/<int:patient_id>/encounters")
def list_encounters(patient_id: int) -> Response:
    patient_or_404(patient_id)
    encounters = db.session.scalars(
        select(Encounter)
        .where(Encounter.patient_id == patient_id)
        .order_by(desc(Encounter.started_at))
    )
    out = []
    for e in encounters:
        events = db.session.scalars(
            select(EncounterEvent)
            .where(EncounterEvent.encounter_id == e.encounter_id)
            .order_by(EncounterEvent.occurred_at)
        )
        out.append(row(e) | {"events": [row(ev) for ev in events]})
    return jsonify(out)


@clinical_bp.post("/patients/<int:patient_id>/encounters")
def create_encounter(patient_id: int) -> tuple[Response, int]:
    patient = patient_or_404(patient_id, allow_patient=False)
    staff = staff_actor()
    data = payload()
    encounter = patient_record.start_encounter(
        db.session(),
        patient=patient,
        user_id=current_actor().user_id,
        encounter_class=str(data.get("encounter_class", "outpatient")),
        location=text(data, "location", 60),
        reason=text(data, "reason", 255),
        attending_id=staff.staff_id,
    )
    audit(
        db.session,
        f"encounter.{encounter.encounter_class.value}",
        f"encounter/{encounter.encounter_id}",
    )
    db.session.commit()
    return jsonify(row(encounter)), 201


def _encounter(encounter_id: int) -> Encounter:
    encounter = db.session.get(Encounter, encounter_id)
    if encounter is None:
        raise ApiError(404, "not_found", "Encounter not found.")
    patient_or_404(encounter.patient_id, allow_patient=False)
    staff_actor()
    return encounter


@clinical_bp.post("/encounters/<int:encounter_id>/transfer")
def transfer_encounter(encounter_id: int) -> Response:
    encounter = patient_record.transfer(
        db.session(),
        _encounter(encounter_id),
        user_id=current_actor().user_id,
        location=text(payload(), "location", 60, required=True) or "",
    )
    audit(db.session, "encounter.transfer", f"encounter/{encounter_id}")
    db.session.commit()
    return jsonify(row(encounter))


@clinical_bp.post("/encounters/<int:encounter_id>/close")
def close_encounter(encounter_id: int) -> Response:
    encounter = patient_record.finish(
        db.session(),
        _encounter(encounter_id),
        user_id=current_actor().user_id,
        disposition=text(payload(), "disposition", 60),
    )
    audit(db.session, "encounter.close", f"encounter/{encounter_id}")
    db.session.commit()
    pending = db.session.scalars(
        select(EncounterDiagnosis).where(
            EncounterDiagnosis.encounter_id == encounter_id,
            EncounterDiagnosis.coding_status != CodingStatus.confirmed,
        )
    ).all()
    return jsonify(row(encounter) | {"pending_coding": len(pending)})


# ---- observations (patient-recorded measures too) ----


@clinical_bp.get("/patients/<int:patient_id>/observations")
def list_observations(patient_id: int) -> Response:
    patient_or_404(patient_id)
    statement = select(Observation).where(Observation.patient_id == patient_id)
    code = request.args.get("code")
    if code:
        statement = statement.where(Observation.loinc_code == code)
    items = db.session.scalars(statement.order_by(Observation.observed_at))
    return jsonify([row(o) for o in items])


@clinical_bp.post("/patients/<int:patient_id>/observations")
def add_measure(patient_id: int) -> tuple[Response, int]:
    """Pain score or range of motion (3.11 trends); patients may add their own."""
    patient_or_404(patient_id)
    data = payload()
    code = str(data.get("code", ""))
    measure = order_service.MEASURES.get(code)
    if measure is None:
        raise ApiError(
            422, "value", "code must be 72514-3 (pain 0-10) or ROM-KNEE-FLEX (degrees)."
        )
    try:
        value = Decimal(str(data.get("value")))
    except Exception as exc:  # noqa: BLE001
        raise ApiError(422, "value", "value must be a number.") from exc
    if not Decimal(measure["low"]) <= value <= Decimal(measure["high"]):
        raise ApiError(
            422,
            "value",
            f"value must be between {measure['low']} and {measure['high']}.",
        )
    actor = current_actor()
    obs = Observation(
        patient_id=patient_id,
        loinc_code=code,
        display=measure["display"],
        value_numeric=value,
        unit=measure["unit"],
        reference_low=Decimal(measure["low"]),
        reference_high=Decimal(measure["high"]),
        source="patient-reported" if actor.is_patient else "clinician",
        recorded_by=actor.user_id,
    )
    db.session.add(obs)
    db.session.flush()
    audit(db.session, "observation.create", f"patient/{patient_id}")
    db.session.commit()
    return jsonify(row(obs)), 201


# ---- orders / RIS


@clinical_bp.get("/orders/catalogue")
def catalogue() -> Response:
    return jsonify(order_service.CATALOGUE)


def order_detail(order: ClinicalOrder, *, for_patient: bool) -> dict[str, Any]:
    names = {s.staff_id: s.full_name for s in db.session.scalars(select(Staff))}
    history = db.session.scalars(
        select(OrderStatusEvent)
        .where(OrderStatusEvent.order_id == order.order_id)
        .order_by(OrderStatusEvent.changed_at, OrderStatusEvent.event_id)
    )
    report = db.session.scalar(
        select(RadiologyReport).where(RadiologyReport.order_id == order.order_id)
    )
    results = db.session.scalars(
        select(Observation)
        .where(Observation.order_id == order.order_id)
        .order_by(Observation.observed_at)
    )
    patient = db.session.get(Patient, order.patient_id)
    result_rows = [row(r) for r in results]
    if for_patient:
        result_rows = [r for r in result_rows if r["status"] != "preliminary"]
    out = row(order) | {
        "patient_name": patient.full_name if patient else None,
        "mrn": patient.mrn if patient else None,
        "ordered_by_name": names.get(order.ordered_by),
        "radiologist_name": (
            names.get(order.radiologist_id) if order.radiologist_id else None
        ),
        "technologist_name": (
            names.get(order.technologist_id) if order.technologist_id else None
        ),
        "history": [row(h) for h in history],
        "results": result_rows,
        "report": None,
    }
    if report is not None and (
        not for_patient or report.status is not ReportStatus.preliminary
    ):
        out["report"] = row(report) | {
            "author_name": names.get(report.author_id),
            "signed_by_name": names.get(report.signed_by) if report.signed_by else None,
        }
    return out


@clinical_bp.get("/orders")
def list_orders() -> Response:
    """Worklist (4.10): filter by category, status, modality, patient or radiologist."""
    actor = current_actor()
    statement = select(ClinicalOrder)
    if actor.is_patient:
        statement = statement.where(ClinicalOrder.patient_id == actor.patient_id)
    elif not (actor.is_staff or actor.is_admin):
        raise ApiError(403, "forbidden", "Not allowed.")
    for key, column, enum in (
        ("category", ClinicalOrder.category, OrderCategory),
        ("status", ClinicalOrder.status, OrderStatus),
    ):
        value = request.args.get(key)
        if value:
            statement = statement.where(
                column.in_([enum_value(enum, v, key) for v in value.split(",")])
            )
    if request.args.get("patient_id", "").isdigit() and not actor.is_patient:
        statement = statement.where(
            ClinicalOrder.patient_id == int(request.args["patient_id"])
        )
    if request.args.get("modality"):
        statement = statement.where(ClinicalOrder.modality == request.args["modality"])
    if request.args.get("mine") == "1" and actor.is_staff:
        statement = statement.where(ClinicalOrder.radiologist_id == actor.staff_id)
    orders = db.session.scalars(
        statement.order_by(
            desc(ClinicalOrder.priority == "stat"),
            ClinicalOrder.scheduled_at.is_(None),
            ClinicalOrder.scheduled_at,
            desc(ClinicalOrder.ordered_at),
        ).limit(300)
    )
    patients = {p.patient_id: p for p in db.session.scalars(select(Patient))}
    return jsonify(
        [
            row(o)
            | {
                "patient_name": patients[o.patient_id].full_name,
                "mrn": patients[o.patient_id].mrn,
            }
            for o in orders
        ]
    )


@clinical_bp.post("/patients/<int:patient_id>/orders")
def place_order(patient_id: int) -> tuple[Response, int]:
    patient = patient_or_404(patient_id, allow_patient=False)
    staff = staff_actor()
    if staff.staff_type not in (StaffType.doctor, StaffType.physiotherapist):
        raise ApiError(
            403, "forbidden", "Orders are placed by doctors or physiotherapists."
        )
    data = payload()
    order = order_service.create_order(
        db.session(),
        patient=patient,
        staff=staff,
        user_id=current_actor().user_id,
        code=str(data.get("code", "")),
        priority=str(data.get("priority", "routine")),
        indication=text(data, "indication", 2000),
        encounter_id=data.get("encounter_id"),
    )
    audit(db.session, "order.create", f"order/{order.order_id}")
    db.session.commit()
    return jsonify(order_detail(order, for_patient=False)), 201


def _order(order_id: int) -> ClinicalOrder:
    order = db.session.get(ClinicalOrder, order_id)
    if order is None:
        raise ApiError(404, "not_found", "Order not found.")
    require_patient_access(order.patient_id, allow_staff=True, allow_admin=True)
    return order


@clinical_bp.get("/orders/<int:order_id>")
def get_order(order_id: int) -> Response:
    order = _order(order_id)
    return jsonify(order_detail(order, for_patient=current_actor().is_patient))


@clinical_bp.post("/orders/<int:order_id>/status")
def change_status(order_id: int) -> Response:
    order = _order(order_id)
    staff = staff_actor()
    data = payload()
    order_service.transition(
        db.session(),
        order,
        str(data.get("status")),
        user_id=current_actor().user_id,
        actor_staff=staff,
        payload=data,
    )
    audit(db.session, f"order.{order.status.value}", f"order/{order_id}")
    db.session.commit()
    return jsonify(order_detail(order, for_patient=False))


@clinical_bp.post("/orders/<int:order_id>/results")
def add_result(order_id: int) -> tuple[Response, int]:
    order = _order(order_id)
    staff_actor()
    data = payload()
    obs = order_service.add_result(
        db.session(),
        order=order,
        user_id=current_actor().user_id,
        value=data.get("value"),
        unit=text(data, "unit", 30),
        source=text(data, "source", 60),
        final=bool(data.get("final", True)),
    )
    audit(db.session, "order.result", f"order/{order_id}")
    db.session.commit()
    return jsonify(row(obs)), 201


@clinical_bp.put("/orders/<int:order_id>/report")
def put_report(order_id: int) -> Response:
    order = _order(order_id)
    staff = staff_actor()
    data = payload()
    report = order_service.save_report(
        db.session(),
        order=order,
        staff=staff,
        fields=data,
        sign=bool(data.get("sign")),
        user_id=current_actor().user_id,
    )
    audit(
        db.session,
        "report." + ("sign" if report.signed_at else "draft"),
        f"order/{order_id}",
    )
    db.session.commit()
    return jsonify(order_detail(order, for_patient=False))


@clinical_bp.get("/ris/dashboard")
@require_roles(UserRole.admin, UserRole.staff)
def ris_dashboard() -> Response:
    return jsonify(order_service.ris_dashboard(db.session()))


@clinical_bp.get("/staff/radiologists")
@require_roles(UserRole.admin, UserRole.staff)
def radiologists() -> Response:
    staff = db.session.scalars(
        select(Staff)
        .where(Staff.staff_type == StaffType.radiologist)
        .order_by(Staff.full_name)
    )
    return jsonify([{"staff_id": s.staff_id, "full_name": s.full_name} for s in staff])


# ---- duplicates, summary, export ----


@clinical_bp.get("/patients/duplicates")
@require_roles(UserRole.admin, UserRole.staff)
def duplicates() -> Response:
    return jsonify(patient_record.find_duplicates(db.session()))


@clinical_bp.get("/patients/<int:patient_id>/summary")
def summary(patient_id: int) -> Response:
    """8.4 Patient summary card: identity, alerts, active problems, recent results."""
    patient = patient_or_404(patient_id)
    allergies = db.session.scalars(
        select(Allergy).where(
            Allergy.patient_id == patient_id, Allergy.status == ActiveStatus.active
        )
    )
    problems = db.session.scalars(
        select(Problem).where(
            Problem.patient_id == patient_id, Problem.status == ProblemStatus.active
        )
    )
    current = db.session.scalar(
        select(Encounter)
        .where(Encounter.patient_id == patient_id, Encounter.ended_at.is_(None))
        .order_by(desc(Encounter.started_at))
    )
    recent = db.session.scalars(
        select(Observation)
        .where(Observation.patient_id == patient_id)
        .order_by(desc(Observation.observed_at))
        .limit(5)
    )
    open_orders = db.session.scalars(
        select(ClinicalOrder).where(
            ClinicalOrder.patient_id == patient_id,
            ClinicalOrder.status.notin_([OrderStatus.reported, OrderStatus.cancelled]),
        )
    )
    pending = db.session.scalars(
        select(EncounterDiagnosis).where(
            EncounterDiagnosis.patient_id == patient_id,
            EncounterDiagnosis.coding_status != CodingStatus.confirmed,
        )
    )
    return jsonify(
        {
            "patient_id": patient.patient_id,
            "mrn": patient.mrn,
            "full_name": patient.full_name,
            "birth_date": patient.birth_date.isoformat(),
            "gender": patient.gender.value,
            "allergies": [row(a) for a in allergies],
            "active_problems": [row(p) for p in problems],
            "current_encounter": row(current) if current else None,
            "recent_observations": [row(o) for o in recent],
            "open_orders": [
                {"order_id": o.order_id, "display": o.display, "status": o.status.value}
                for o in open_orders
            ],
            "pending_coding": len(list(pending)),
            "consents": consent_state(patient_id),
        }
    )


@clinical_bp.get("/research/export.csv")
@require_roles(UserRole.admin)
def research_export() -> Response:
    """3.4 De-identified export: only consenting patients, no direct identifiers.

    Identifiers are replaced by a salted hash, birth date by birth year, and
    only coded data (problems, observations) is included.
    """
    salt = str(current_app.config["JWT_SECRET_KEY"])
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["pseudonym", "birth_year", "sex", "kind", "code", "value", "unit", "date"]
    )
    for patient in db.session.scalars(select(Patient).order_by(Patient.patient_id)):
        consent = consent_state(patient.patient_id).get(ConsentScope.research.value)
        if not consent or not consent["granted"]:
            continue
        pseudonym = hashlib.sha256(f"{salt}:{patient.patient_id}".encode()).hexdigest()[
            :16
        ]
        base = [pseudonym, patient.birth_date.year, patient.gender.value]
        for p in db.session.scalars(
            select(Problem).where(Problem.patient_id == patient.patient_id)
        ):
            writer.writerow(
                base
                + [
                    "problem",
                    p.icd10_code or "",
                    p.status.value,
                    "",
                    (p.onset_date or ""),
                ]
            )
        for o in db.session.scalars(
            select(Observation).where(Observation.patient_id == patient.patient_id)
        ):
            writer.writerow(
                base
                + [
                    "observation",
                    o.loinc_code,
                    o.value_numeric if o.value_numeric is not None else "",
                    o.unit or "",
                    o.observed_at.date(),
                ]
            )
    audit(db.session, "research.export", "patients")
    db.session.commit()
    return Response(
        buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=hcis-deidentified.csv"},
    )


# ---- terminology and coding (SB1.6-SB1.12) ----


@clinical_bp.get("/terminology/releases")
@require_roles(UserRole.admin, UserRole.staff)
def releases() -> Response:
    items = db.session.scalars(
        select(TerminologyRelease).order_by(desc(TerminologyRelease.imported_at))
    )
    return jsonify([row(r) for r in items])


@clinical_bp.post("/terminology/releases")
@require_roles(UserRole.admin)
def import_release() -> tuple[Response, int]:
    release = terminology.import_release(db.session(), payload())
    audit(db.session, "terminology.import", f"release/{release.release_id}")
    db.session.commit()
    return jsonify(row(release)), 201


@clinical_bp.post("/terminology/releases/<int:release_id>/activate")
@require_roles(UserRole.admin)
def activate(release_id: int) -> Response:
    release = db.session.get(TerminologyRelease, release_id)
    if release is None:
        raise ApiError(404, "not_found", "Release not found.")
    terminology.activate_release(db.session(), release)
    audit(db.session, "terminology.activate", f"release/{release_id}")
    db.session.commit()
    return jsonify(row(release))


@clinical_bp.get("/terminology/search")
@require_roles(UserRole.admin, UserRole.staff)
def search_concepts() -> Response:
    query = (request.args.get("q") or "").strip()
    if len(query) < 2:
        raise ApiError(422, "value", "Type at least 2 characters.")
    release = terminology.active_release(db.session())
    return jsonify(
        {
            "release": {
                "name": release.name,
                "version": release.version,
                "fictional": release.fictional,
            },
            "items": [
                row(c, exclude=("id",)) for c in terminology.search(db.session(), query)
            ],
        }
    )


def diagnosis_detail(diagnosis: EncounterDiagnosis) -> dict[str, Any]:
    patient = db.session.get(Patient, diagnosis.patient_id)
    groups = terminology.suggestion(
        db.session(), diagnosis, patient.birth_date if patient else None
    )
    links = db.session.scalars(
        select(DiagnosisIcd10)
        .where(DiagnosisIcd10.diagnosis_id == diagnosis.diagnosis_id)
        .order_by(DiagnosisIcd10.map_group)
    )
    release = db.session.get(TerminologyRelease, diagnosis.release_id)
    codes = []
    for link in links:
        code = db.session.get(Icd10Code, link.icd10_code)
        codes.append(row(link) | {"description": code.description if code else None})
    return row(diagnosis) | {
        "patient_name": patient.full_name if patient else None,
        "release": f"{release.name} {release.version}" if release else None,
        "fictional": bool(release and release.fictional),
        "suggestions": [g.as_dict() for g in groups],
        "codes": codes,
    }


@clinical_bp.get("/patients/<int:patient_id>/diagnoses")
def list_diagnoses(patient_id: int) -> Response:
    patient_or_404(patient_id)
    items = db.session.scalars(
        select(EncounterDiagnosis)
        .where(EncounterDiagnosis.patient_id == patient_id)
        .order_by(desc(EncounterDiagnosis.recorded_at))
    )
    actor = current_actor()
    out = [diagnosis_detail(d) for d in items]
    if actor.is_patient:  # only confirmed codes are "assigned"
        out = [
            d | {"codes": d["codes"] if d["coding_status"] == "confirmed" else []}
            for d in out
        ]
    return jsonify(out)


@clinical_bp.post("/patients/<int:patient_id>/diagnoses")
def add_diagnosis(patient_id: int) -> tuple[Response, int]:
    patient = patient_or_404(patient_id, allow_patient=False)
    staff = staff_actor()
    data = payload()
    context = data.get("context") or []
    if not isinstance(context, list) or not all(isinstance(c, str) for c in context):
        raise ApiError(422, "value", "context must be a list of concept identifiers.")
    diagnosis, _ = terminology.record_diagnosis(
        db.session(),
        patient_id=patient_id,
        staff_id=staff.staff_id,
        concept_id=str(data.get("concept_id", "")),
        context=context,
        encounter_id=data.get("encounter_id"),
        birth_date=patient.birth_date,
    )
    audit(db.session, "diagnosis.create", f"diagnosis/{diagnosis.diagnosis_id}")
    db.session.commit()
    return jsonify(diagnosis_detail(diagnosis)), 201


@clinical_bp.get("/diagnoses/pending")
@require_roles(UserRole.admin, UserRole.staff)
def pending_review() -> Response:
    """SB1.9 review list: diagnoses whose coding is not confirmed."""
    items = db.session.scalars(
        select(EncounterDiagnosis)
        .where(EncounterDiagnosis.coding_status != CodingStatus.confirmed)
        .order_by(EncounterDiagnosis.recorded_at)
    )
    return jsonify([diagnosis_detail(d) for d in items])


@clinical_bp.put("/diagnoses/<int:diagnosis_id>/codes")
def set_codes(diagnosis_id: int) -> Response:
    diagnosis = db.session.get(EncounterDiagnosis, diagnosis_id)
    if diagnosis is None:
        raise ApiError(404, "not_found", "Diagnosis not found.")
    patient = patient_or_404(diagnosis.patient_id, allow_patient=False)
    staff = staff_actor()
    if staff.staff_type not in (StaffType.doctor, StaffType.radiologist):
        raise ApiError(403, "forbidden", "Only a doctor can confirm diagnosis coding.")
    data = payload()
    selections = data.get("selections") or []
    if not isinstance(selections, list):
        raise ApiError(422, "value", "selections must be a list.")
    terminology.confirm_codes(
        db.session(),
        diagnosis,
        staff.staff_id,
        selections,
        patient.birth_date,
        confirm=bool(data.get("confirm")),
    )
    audit(
        db.session,
        "diagnosis." + ("confirm" if data.get("confirm") else "draft"),
        f"diagnosis/{diagnosis_id}",
    )
    db.session.commit()
    return jsonify(diagnosis_detail(diagnosis))


@clinical_bp.get("/terminology/status")
@require_roles(UserRole.admin, UserRole.staff)
def terminology_status() -> Response:
    active = db.session.scalar(
        select(TerminologyRelease).where(
            TerminologyRelease.status == ReleaseStatus.active
        )
    )
    return jsonify({"active": row(active) if active else None})
