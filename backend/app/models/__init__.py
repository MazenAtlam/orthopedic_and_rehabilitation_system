"""Declarative ORM models for the 17-table Phase 1 schema."""

from app.models.account_token import AccountToken, TokenPurpose
from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.audit_log import AuditLog
from app.models.exercise import ExerciseAttempt, ExerciseLimit
from app.models.base import Base
from app.models.billing import (
    InsuranceCoverage,
    Invoice,
    InvoiceItem,
    InvoiceStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Service,
)
from app.models.icd10_code import Icd10Code
from app.models.imaging import (
    Annotation,
    AnnotationType,
    CdssResult,
    KeyImage,
    ReviewStatus,
    Scan,
)
from app.models.inventory import StockItem, StockMovement
from app.models.medical_record import MedicalRecord, MedicalRecordVersion
from app.models.patient import Gender, Patient
from app.models.clinical import (
    ActiveStatus,
    Allergy,
    ClinicalNote,
    ClinicalOrder,
    CodingStatus,
    Consent,
    ConsentScope,
    DiagnosisIcd10,
    Encounter,
    EncounterClass,
    EncounterDiagnosis,
    EncounterEvent,
    EncounterEventType,
    EncounterStatus,
    Icd10MapRule,
    Observation,
    ObservationStatus,
    OrderCategory,
    OrderPriority,
    OrderStatus,
    OrderStatusEvent,
    Problem,
    ProblemStatus,
    RadiologyReport,
    ReleaseStatus,
    ReportStatus,
    Severity,
    SnomedConcept,
    TerminologyRelease,
)
from app.models.hl7_message import Hl7Direction, Hl7Message, Hl7Status
from app.models.prescription import Prescription
from app.models.rehab_session import RehabSession
from app.models.staff import Staff, StaffType
from app.models.treatment_plan import TreatmentPlan, TreatmentPlanStatus
from app.models.user import User, UserRole

metadata = Base.metadata

__all__ = [
    "StockItem",
    "StockMovement",
    "ExerciseAttempt",
    "ExerciseLimit",
    "ActiveStatus",
    "Allergy",
    "ClinicalNote",
    "ClinicalOrder",
    "CodingStatus",
    "Consent",
    "ConsentScope",
    "DiagnosisIcd10",
    "Encounter",
    "EncounterClass",
    "EncounterDiagnosis",
    "EncounterEvent",
    "EncounterEventType",
    "EncounterStatus",
    "Icd10MapRule",
    "Observation",
    "ObservationStatus",
    "OrderCategory",
    "OrderPriority",
    "OrderStatus",
    "OrderStatusEvent",
    "Problem",
    "ProblemStatus",
    "RadiologyReport",
    "ReleaseStatus",
    "ReportStatus",
    "Severity",
    "SnomedConcept",
    "TerminologyRelease",
    "AccountToken",
    "Annotation",
    "AnnotationType",
    "KeyImage",
    "Appointment",
    "AppointmentStatus",
    "AppointmentType",
    "AuditLog",
    "Base",
    "CdssResult",
    "Gender",
    "Hl7Direction",
    "Hl7Message",
    "Hl7Status",
    "Icd10Code",
    "InsuranceCoverage",
    "Invoice",
    "InvoiceItem",
    "InvoiceStatus",
    "MedicalRecord",
    "MedicalRecordVersion",
    "Patient",
    "Payment",
    "PaymentMethod",
    "PaymentStatus",
    "Prescription",
    "RehabSession",
    "ReviewStatus",
    "Scan",
    "Service",
    "Staff",
    "StaffType",
    "TreatmentPlan",
    "TokenPurpose",
    "TreatmentPlanStatus",
    "User",
    "UserRole",
    "metadata",
]
