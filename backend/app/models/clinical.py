"""Clinical record, orders/RIS and terminology tables (lectures 2-4, SB1).

* Patient record: allergies (2.22), problem list (2.20), SOAP notes (3.9),
  consent (8.3), encounters with admission/transfer/discharge (2.11, 7.24-7.26).
* Orders (2.12, 2.24) and the RIS workflow (4.1-4.20): one ``clinical_order``
  table for imaging, lab and rehab orders with an accession number, a status
  machine and its timestamped history; LOINC-coded observations with UCUM
  units and reference ranges (3.14, 3.21, 3.22); structured radiology reports
  with preliminary → final sign-off (4.35-4.38).
* Terminology (SB1.6-SB1.12): SNOMED CT concepts and the SNOMED → ICD-10 map
  rules of a release, and encounter diagnoses that go through coding before
  billing. The bundled release is FICTIONAL demo data, not licensed SNOMED CT.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _enum(enum: type[Enum], name: str) -> SqlEnum:
    return SqlEnum(
        enum, name=name, native_enum=False, create_constraint=True, length=20
    )


def _now_column() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


def _patient_fk() -> Mapped[int]:
    return mapped_column(
        Integer,
        ForeignKey("patient.patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )


def _staff_fk(nullable: bool = True) -> Any:
    return mapped_column(
        Integer, ForeignKey("staff.staff_id", ondelete="RESTRICT"), nullable=nullable
    )


# ---------------------------------------------------------------- patient record


class Severity(str, Enum):
    mild = "mild"
    moderate = "moderate"
    severe = "severe"


class ActiveStatus(str, Enum):
    active = "active"
    inactive = "inactive"
    entered_in_error = "entered_in_error"


class Allergy(Base):
    __tablename__ = "allergy"

    allergy_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = _patient_fk()
    substance: Mapped[str] = mapped_column(String(150), nullable=False)
    reaction: Mapped[str | None] = mapped_column(String(255), nullable=True)
    severity: Mapped[Severity] = mapped_column(
        _enum(Severity, "allergy_severity_values"), nullable=False
    )
    status: Mapped[ActiveStatus] = mapped_column(
        _enum(ActiveStatus, "allergy_status_values"),
        nullable=False,
        server_default="active",
    )
    # Patient-reported entries (2.17) are flagged; staff entries are clinician-verified.
    patient_reported: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    # 2.18: entries imported from another system keep their origin.
    source: Mapped[str | None] = mapped_column(String(120), nullable=True)
    recorded_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False
    )
    recorded_at: Mapped[datetime] = _now_column()


class ProblemStatus(str, Enum):
    active = "active"
    resolved = "resolved"
    historical = "historical"


class Problem(Base):
    __tablename__ = "problem"
    __table_args__ = (
        CheckConstraint(
            (
                "resolved_date IS NULL OR onset_date "
                "IS NULL OR resolved_date >= onset_date"
            ),
            name="problem_resolved_after_onset",
        ),
    )

    problem_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = _patient_fk()
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    icd10_code: Mapped[str | None] = mapped_column(
        String(10), ForeignKey("icd10_code.code", ondelete="RESTRICT"), nullable=True
    )
    status: Mapped[ProblemStatus] = mapped_column(
        _enum(ProblemStatus, "problem_status_values"),
        nullable=False,
        server_default="active",
    )
    onset_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    resolved_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str | None] = mapped_column(String(120), nullable=True)
    recorded_by: Mapped[int] = _staff_fk(nullable=False)
    recorded_at: Mapped[datetime] = _now_column()


class EncounterClass(str, Enum):
    outpatient = "outpatient"
    inpatient = "inpatient"
    emergency = "emergency"


class EncounterStatus(str, Enum):
    in_progress = "in_progress"
    finished = "finished"
    cancelled = "cancelled"


class Encounter(Base):
    """A visit or a hospital stay; ADT messages follow its admit/transfer/discharge."""

    __tablename__ = "encounter"
    __table_args__ = (
        CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="encounter_end_after_start",
        ),
    )

    encounter_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = _patient_fk()
    encounter_class: Mapped[EncounterClass] = mapped_column(
        _enum(EncounterClass, "encounter_class_values"), nullable=False
    )
    status: Mapped[EncounterStatus] = mapped_column(
        _enum(EncounterStatus, "encounter_status_values"),
        nullable=False,
        server_default="in_progress",
    )
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    location: Mapped[str | None] = mapped_column(String(60), nullable=True)
    attending_id: Mapped[int | None] = _staff_fk()
    started_at: Mapped[datetime] = _now_column()
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    discharge_disposition: Mapped[str | None] = mapped_column(String(60), nullable=True)


class EncounterEventType(str, Enum):
    admit = "admit"
    transfer = "transfer"
    discharge = "discharge"
    visit = "visit"


class EncounterEvent(Base):
    """Movement history of an encounter (who moved the patient, where, when)."""

    __tablename__ = "encounter_event"

    event_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    encounter_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("encounter.encounter_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[EncounterEventType] = mapped_column(
        _enum(EncounterEventType, "encounter_event_type_values"), nullable=False
    )
    location: Mapped[str | None] = mapped_column(String(60), nullable=True)
    occurred_at: Mapped[datetime] = _now_column()
    recorded_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False
    )


class ClinicalNote(Base):
    """SOAP progress note (3.9). Notes are never edited; an amendment is a new note."""

    __tablename__ = "clinical_note"

    note_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = _patient_fk()
    encounter_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("encounter.encounter_id", ondelete="RESTRICT"),
        nullable=True,
    )
    author_id: Mapped[int] = _staff_fk(nullable=False)
    subjective: Mapped[str | None] = mapped_column(Text, nullable=True)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    assessment: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan: Mapped[str | None] = mapped_column(Text, nullable=True)
    amends_note_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("clinical_note.note_id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = _now_column()


class ConsentScope(str, Enum):
    data_sharing = "data_sharing"  # exchange with other providers (HL7/FHIR)
    research = "research"  # de-identified research export
    portal_results = "portal_results"  # release results to the patient portal


class Consent(Base):
    """Latest row per (patient, scope) wins; withdrawals are new rows (8.3)."""

    __tablename__ = "consent"

    consent_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = _patient_fk()
    scope: Mapped[ConsentScope] = mapped_column(
        _enum(ConsentScope, "consent_scope_values"), nullable=False
    )
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    recorded_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False
    )
    recorded_at: Mapped[datetime] = _now_column()


# ---------------------------------------------------------------- orders and RIS


class OrderCategory(str, Enum):
    imaging = "imaging"
    lab = "lab"
    rehab = "rehab"


class OrderPriority(str, Enum):
    routine = "routine"
    urgent = "urgent"
    stat = "stat"


class OrderStatus(str, Enum):
    requested = "requested"
    scheduled = "scheduled"
    arrived = "arrived"
    in_progress = "in_progress"
    completed = "completed"
    reported = "reported"
    cancelled = "cancelled"


class ClinicalOrder(Base):
    __tablename__ = "clinical_order"
    __table_args__ = (
        UniqueConstraint("accession_number", name="clinical_order_accession_once"),
        CheckConstraint(
            "duration_minutes IS NULL OR duration_minutes BETWEEN 5 AND 480",
            name="clinical_order_duration_range",
        ),
        Index("ix_clinical_order_status", "status", "category"),
    )

    order_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = _patient_fk()
    encounter_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("encounter.encounter_id", ondelete="RESTRICT"),
        nullable=True,
    )
    category: Mapped[OrderCategory] = mapped_column(
        _enum(OrderCategory, "clinical_order_category_values"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    code_system: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="LOINC"
    )
    display: Mapped[str] = mapped_column(String(150), nullable=False)
    priority: Mapped[OrderPriority] = mapped_column(
        _enum(OrderPriority, "clinical_order_priority_values"),
        nullable=False,
        server_default="routine",
    )
    status: Mapped[OrderStatus] = mapped_column(
        _enum(OrderStatus, "clinical_order_status_values"),
        nullable=False,
        server_default="requested",
    )
    indication: Mapped[str | None] = mapped_column(Text, nullable=True)
    ordered_by: Mapped[int] = _staff_fk(nullable=False)
    ordered_at: Mapped[datetime] = _now_column()
    # Imaging (RIS) details
    accession_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    modality: Mapped[str | None] = mapped_column(String(10), nullable=True)
    body_part: Mapped[str | None] = mapped_column(String(50), nullable=True)
    device: Mapped[str | None] = mapped_column(String(60), nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    technologist_id: Mapped[int | None] = _staff_fk()
    radiologist_id: Mapped[int | None] = _staff_fk()
    scan_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("scan.scan_id", ondelete="RESTRICT"), nullable=True
    )
    price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class OrderStatusEvent(Base):
    """Every status change with time and actor (4.9 turnaround, audit)."""

    __tablename__ = "order_status_event"

    event_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clinical_order.order_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    changed_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False
    )
    changed_at: Mapped[datetime] = _now_column()
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)


class ObservationStatus(str, Enum):
    preliminary = "preliminary"
    final = "final"
    corrected = "corrected"


class Observation(Base):
    """A coded result (lab value, vital sign, pain score, range of motion)."""

    __tablename__ = "observation"

    observation_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = _patient_fk()
    order_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("clinical_order.order_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    loinc_code: Mapped[str] = mapped_column(String(20), nullable=False)
    display: Mapped[str] = mapped_column(String(150), nullable=False)
    value_numeric: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(30), nullable=True)  # UCUM
    reference_low: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    reference_high: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4), nullable=True
    )
    flag: Mapped[str | None] = mapped_column(
        String(2), nullable=True
    )  # N, H, L (HL7 table 0078)
    status: Mapped[ObservationStatus] = mapped_column(
        _enum(ObservationStatus, "observation_status_values"),
        nullable=False,
        server_default="final",
    )
    # Source metadata (3.22): which system/device/person produced the value.
    source: Mapped[str] = mapped_column(
        String(60), nullable=False, server_default="HCIS_EMR"
    )
    original_value: Mapped[str | None] = mapped_column(String(60), nullable=True)
    original_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    observed_at: Mapped[datetime] = _now_column()
    recorded_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=True
    )


class ReportStatus(str, Enum):
    preliminary = "preliminary"
    final = "final"
    amended = "amended"


class RadiologyReport(Base):
    __tablename__ = "radiology_report"
    __table_args__ = (
        UniqueConstraint("order_id", name="radiology_report_one_per_order"),
        CheckConstraint(
            (
                "status = 'preliminary' OR (signed_by "
                "IS NOT NULL AND signed_at IS NOT NULL)"
            ),
            name="radiology_report_final_is_signed",
        ),
    )

    report_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clinical_order.order_id", ondelete="RESTRICT"),
        nullable=False,
    )
    indication: Mapped[str | None] = mapped_column(Text, nullable=True)
    technique: Mapped[str | None] = mapped_column(Text, nullable=True)
    findings: Mapped[str] = mapped_column(Text, nullable=False)
    impression: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        _enum(ReportStatus, "radiology_report_status_values"),
        nullable=False,
        server_default="preliminary",
    )
    author_id: Mapped[int] = _staff_fk(nullable=False)
    signed_by: Mapped[int | None] = _staff_fk()
    signed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = _now_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# ---------------------------------------------------------------- terminology


class ReleaseStatus(str, Enum):
    draft = "draft"
    active = "active"
    retired = "retired"


class TerminologyRelease(Base):
    __tablename__ = "terminology_release"
    __table_args__ = (
        UniqueConstraint("name", "version", name="terminology_release_once"),
    )

    release_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[ReleaseStatus] = mapped_column(
        _enum(ReleaseStatus, "terminology_release_status_values"),
        nullable=False,
        server_default="draft",
    )
    fictional: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    imported_at: Mapped[datetime] = _now_column()
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SnomedConcept(Base):
    __tablename__ = "snomed_concept"
    __table_args__ = (
        UniqueConstraint("release_id", "concept_id", name="snomed_concept_once"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    release_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("terminology_release.release_id", ondelete="RESTRICT"),
        nullable=False,
    )
    concept_id: Mapped[str] = mapped_column(String(20), nullable=False)
    term: Mapped[str] = mapped_column(String(255), nullable=False)
    semantic_tag: Mapped[str | None] = mapped_column(String(40), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class Icd10MapRule(Base):
    """One row of a complex map: group → priority → rule → target (or advice only).

    ``rule`` is ``TRUE``, ``OTHERWISE TRUE``, ``IFA <concept> | <term>`` (the
    patient has that finding/context) or ``IFA AGE >= n`` / ``IFA AGE < n``.
    """

    __tablename__ = "icd10_map_rule"
    __table_args__ = (
        UniqueConstraint(
            "release_id",
            "snomed_concept",
            "map_group",
            "map_priority",
            name="icd10_map_rule_once",
        ),
    )

    rule_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    release_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("terminology_release.release_id", ondelete="RESTRICT"),
        nullable=False,
    )
    snomed_concept: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    map_group: Mapped[int] = mapped_column(Integer, nullable=False)
    map_priority: Mapped[int] = mapped_column(Integer, nullable=False)
    map_rule: Mapped[str] = mapped_column(String(255), nullable=False)
    map_advice: Mapped[str | None] = mapped_column(String(255), nullable=True)
    map_target: Mapped[str | None] = mapped_column(String(10), nullable=True)


class CodingStatus(str, Enum):
    pending_coding = "pending_coding"  # map needs a clinician decision
    proposed = "proposed"  # the map produced codes; waiting for confirmation
    confirmed = "confirmed"


class EncounterDiagnosis(Base):
    __tablename__ = "encounter_diagnosis"

    diagnosis_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = _patient_fk()
    encounter_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("encounter.encounter_id", ondelete="RESTRICT"),
        nullable=True,
    )
    release_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("terminology_release.release_id", ondelete="RESTRICT"),
        nullable=False,
    )
    snomed_concept: Mapped[str] = mapped_column(String(20), nullable=False)
    term: Mapped[str] = mapped_column(String(255), nullable=False)
    context: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )  # IFA concepts present
    coding_status: Mapped[CodingStatus] = mapped_column(
        _enum(CodingStatus, "encounter_diagnosis_coding_status_values"), nullable=False
    )
    map_advice: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[int] = _staff_fk(nullable=False)
    recorded_at: Mapped[datetime] = _now_column()
    confirmed_by: Mapped[int | None] = _staff_fk()
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    corrected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )


class DiagnosisIcd10(Base):
    """ICD-10 codes of a diagnosis (one per map group; a clinician may correct them)."""

    __tablename__ = "diagnosis_icd10"
    __table_args__ = (
        UniqueConstraint(
            "diagnosis_id", "map_group", name="diagnosis_icd10_group_once"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    diagnosis_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("encounter_diagnosis.diagnosis_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    map_group: Mapped[int] = mapped_column(Integer, nullable=False)
    icd10_code: Mapped[str] = mapped_column(
        String(10), ForeignKey("icd10_code.code", ondelete="RESTRICT"), nullable=False
    )
    rule_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("icd10_map_rule.rule_id", ondelete="RESTRICT"),
        nullable=True,
    )
