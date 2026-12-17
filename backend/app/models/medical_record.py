"""Musculoskeletal encounter model for F06."""

from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.icd10_code import Icd10Code
    from app.models.imaging import Scan
    from app.models.patient import Patient
    from app.models.prescription import Prescription
    from app.models.staff import Staff


class MedicalRecord(Base):
    """A visit record with a mandatory ICD-10 diagnosis code."""

    __tablename__ = "medical_record"
    __table_args__ = (
        UniqueConstraint("record_id", "patient_id", name="record_id_patient_key"),
    )

    record_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    patient_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("patient.patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    staff_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("staff.staff_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    visit_date: Mapped[date] = mapped_column(Date, nullable=False)
    chief_complaint: Mapped[str | None] = mapped_column(Text, nullable=True)
    affected_area: Mapped[str | None] = mapped_column(String(100), nullable=True)
    diagnosis: Mapped[str | None] = mapped_column(Text, nullable=True)
    icd10_code: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("icd10_code.code", ondelete="RESTRICT"),
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # B3.3 optimistic concurrency: an edit must name the version it started from.
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    patient: Mapped["Patient"] = relationship(
        back_populates="medical_records", foreign_keys=[patient_id]
    )
    staff: Mapped["Staff"] = relationship(
        back_populates="medical_records", foreign_keys=[staff_id]
    )
    icd10: Mapped["Icd10Code"] = relationship(
        back_populates="medical_records", foreign_keys=[icd10_code]
    )
    prescriptions: Mapped[list["Prescription"]] = relationship(
        back_populates="record", foreign_keys="Prescription.record_id"
    )
    scans: Mapped[list["Scan"]] = relationship(
        back_populates="record", foreign_keys="Scan.record_id"
    )

    def __repr__(self) -> str:
        return (
            f"<MedicalRecord(record_id={self.record_id!r}, "
            f"visit_date={self.visit_date!r})>"
        )


class MedicalRecordVersion(Base):
    """B3.2 record versioning: the state of a record before each change."""

    __tablename__ = "medical_record_version"
    __table_args__ = (
        UniqueConstraint("record_id", "version", name="medical_record_version_key"),
    )

    version_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    record_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("medical_record.record_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    change_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    changed_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
