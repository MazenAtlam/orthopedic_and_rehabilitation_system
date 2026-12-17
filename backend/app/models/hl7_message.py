"""HL7 v2 message log: the outbox for sent messages and the inbox for received ones."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import (
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Hl7Direction(str, Enum):
    outbound = "outbound"
    inbound = "inbound"


class Hl7Status(str, Enum):
    """pending → sent | error | retrying → failed; inbound: processed | rejected."""

    pending = "pending"
    sent = "sent"
    error = "error"
    retrying = "retrying"
    failed = "failed"
    processed = "processed"
    rejected = "rejected"


class Hl7Message(Base):
    __tablename__ = "hl7_message"
    __table_args__ = (
        # Duplicate suppression: one row per (direction, sender, MSH-10).
        UniqueConstraint(
            "direction", "sender", "control_id", name="hl7_message_control_id_once"
        ),
        Index("ix_hl7_message_status_next", "status", "next_attempt_at"),
    )

    message_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    direction: Mapped[Hl7Direction] = mapped_column(
        SqlEnum(
            Hl7Direction,
            name="hl7_message_direction_values",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    message_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    control_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sender: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="HCIS_EMR"
    )
    receiver: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[Hl7Status] = mapped_column(
        SqlEnum(
            Hl7Status,
            name="hl7_message_status_values",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=False,
    )
    ack_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    ack_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    patient_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("patient.patient_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    # What caused it, e.g. "appointment:12" or "patient:3".
    trigger: Mapped[str | None] = mapped_column(String(80), nullable=True)
    replay_of: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("hl7_message.message_id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
