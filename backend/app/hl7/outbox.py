"""HL7 interface engine: outbox with retry/replay and the inbound handler (B3.4).

* ``emit`` stores an outbound message in the same transaction as the clinical
  change that caused it (transactional outbox), so a message is never lost and
  never sent for a change that was rolled back.
* ``dispatch_pending`` sends due messages over MLLP and records the ACK:
  AA → sent; AE/AR → error (needs a person); no answer → retry with
  exponential backoff (1, 2, 4, 8 minutes) until ``MAX_ATTEMPTS`` → failed.
* ``replay`` sends a copy of an old message with a new control ID.
* ``handle_inbound`` validates a received message, suppresses duplicates by
  MSH-10 (returns the original ACK), answers QBP^Q21 with RSP^K21 and ACKs
  everything else.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone

from flask import current_app, g, has_app_context, has_request_context
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.hl7 import builders, mllp
from app.hl7.message import Hl7ParseError, Message, parse
from app.hl7.validate import ack_code, validate
from app.models.hl7_message import Hl7Direction, Hl7Message, Hl7Status
from app.models.patient import Patient

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


def enabled() -> bool:
    return bool(has_app_context() and current_app.config.get("HL7_ENABLED", True))


def emit(
    session: Session,
    message: Message,
    *,
    patient_id: int | None = None,
    trigger: str | None = None,
) -> Hl7Message | None:
    """Queue an outbound message inside the caller's transaction. Never raises."""
    if not enabled():
        return None
    try:
        row = Hl7Message(
            direction=Hl7Direction.outbound,
            message_type=message.message_type,
            control_id=message.control_id,
            sender=message.get("MSH-3-1") or "HCIS_EMR",
            receiver=message.get("MSH-5-1") or None,
            raw=message.encode(),
            status=Hl7Status.pending,
            next_attempt_at=_now(),
            patient_id=patient_id,
            trigger=trigger,
        )
        session.add(row)
        session.flush()
        if has_request_context():
            g.setdefault("hl7_dispatch", []).append(row.message_id)
        return row
    except Exception:  # pragma: no cover - messaging must not block patient care
        log.exception("Could not queue HL7 %s", message.message_type)
        return None


def gateway() -> tuple[str, int] | None:
    host = current_app.config.get("HL7_GATEWAY_HOST")
    port = current_app.config.get("HL7_GATEWAY_PORT")
    if not host or not port:
        return None
    return str(host), int(port)


def send_now(session: Session, row: Hl7Message) -> Hl7Message:
    """One delivery attempt; updates the row (caller commits)."""
    target = gateway()
    if target is None:
        row.last_error = "No HL7 receiver is configured (HL7_GATEWAY_HOST/PORT)."
        return row
    row.attempts += 1
    try:
        if relay := current_app.extensions.get("demo_mllp"):
            reply_raw = relay(row.raw)
        else:
            reply_raw = mllp.send(
                *target,
                row.raw,
                timeout=float(current_app.config.get("HL7_TIMEOUT_SECONDS", 5)),
            )
        reply = parse(reply_raw)
        code = reply.get("MSA-1") or "AE"
        row.ack_code = code[:2]
        row.ack_raw = reply_raw
        row.sent_at = _now()
        if reply.get("MSA-2") and reply.get("MSA-2") != row.control_id:
            row.status = Hl7Status.error
            row.last_error = "The ACK refers to a different control ID."
        elif code in ("AA", "CA"):
            row.status = Hl7Status.sent
            row.last_error = None
            row.next_attempt_at = None
        else:
            row.status = Hl7Status.error
            row.last_error = (
                reply.get("MSA-3") or reply.get("ERR-8") or f"Receiver answered {code}."
            )
            row.next_attempt_at = None
    except (OSError, ConnectionError, TimeoutError, ValueError, Hl7ParseError) as exc:
        row.last_error = f"Delivery failed: {exc}"
        if row.attempts >= MAX_ATTEMPTS:
            row.status = Hl7Status.failed
            row.next_attempt_at = None
        else:
            row.status = Hl7Status.retrying
            row.next_attempt_at = _now() + timedelta(minutes=2 ** (row.attempts - 1))
    return row


def due(
    session: Session, limit: int = 20, ids: list[int] | None = None
) -> list[Hl7Message]:
    statement = select(Hl7Message).where(
        Hl7Message.direction == Hl7Direction.outbound,
        Hl7Message.status.in_([Hl7Status.pending, Hl7Status.retrying]),
        or_(Hl7Message.next_attempt_at.is_(None), Hl7Message.next_attempt_at <= _now()),
    )
    if cutoff := current_app.config.get("DEMO_INTERFACE_START"):
        statement = statement.where(Hl7Message.created_at >= cutoff)
    if ids is not None:
        statement = statement.where(Hl7Message.message_id.in_(ids))
    return list(session.scalars(statement.order_by(Hl7Message.message_id).limit(limit)))


def dispatch_pending(
    session: Session, limit: int = 20, ids: list[int] | None = None
) -> int:
    if gateway() is None:
        return 0
    rows = due(session, limit, ids)
    for row in rows:
        send_now(session, row)
    session.commit()
    return len(rows)


def retry(session: Session, row: Hl7Message) -> Hl7Message:
    """Manual retry of an errored or failed message (same control ID)."""
    row.status = Hl7Status.pending
    row.next_attempt_at = _now()
    row.last_error = None
    session.flush()
    return send_now(session, row)


def replay(session: Session, row: Hl7Message) -> Hl7Message:
    """Send a copy with a new MSH-10 and MSH-7 (the receiver treats it as new)."""
    message = parse(row.raw)
    header = message.segments[0]
    header.fields[9] = builders.new_control_id()  # MSH-10
    header.fields[6] = builders.ts()  # MSH-7
    copy = Hl7Message(
        direction=Hl7Direction.outbound,
        message_type=row.message_type,
        control_id=message.control_id,
        sender=row.sender,
        receiver=row.receiver,
        raw=message.encode(),
        status=Hl7Status.pending,
        next_attempt_at=_now(),
        patient_id=row.patient_id,
        trigger=row.trigger,
        replay_of=row.message_id,
    )
    session.add(copy)
    session.flush()
    return send_now(session, copy)


# ---------- inbound ----------

_PID_LIKE = re.compile(r"^P0*(\d+)$")


def find_patients(session: Session, identifier: str) -> list[Patient]:
    """Look up by our patient identifier (P000007), MRN or national ID."""
    identifier = identifier.strip()
    if not identifier:
        return []
    match = _PID_LIKE.match(identifier)
    if match:
        patient = session.get(Patient, int(match.group(1)))
        return [patient] if patient else []
    conditions = [Patient.national_id == identifier]
    if hasattr(Patient, "mrn"):
        conditions.append(Patient.mrn == identifier)
    return list(session.scalars(select(Patient).where(or_(*conditions)).limit(10)))


def handle_inbound(session: Session, raw: str) -> str:
    """Process one received message and return the reply to send back."""
    try:
        message = parse(raw)
    except Hl7ParseError as exc:
        return builders.ack(
            None,
            "AR",
            str(exc),
            [{"code": "100", "location": "MSH", "message": str(exc)}],
        ).encode()

    sender = message.get("MSH-3-1") or "UNKNOWN"
    control_id = message.control_id or ""
    if control_id:
        existing = session.scalar(
            select(Hl7Message).where(
                Hl7Message.direction == Hl7Direction.inbound,
                Hl7Message.sender == sender,
                Hl7Message.control_id == control_id,
            )
        )
        if existing is not None and existing.ack_raw:
            return existing.ack_raw  # duplicate: same answer, no reprocessing

    issues = validate(message)
    code = ack_code(issues)
    patient_id = None
    if code == "AA" and message.message_type == "QBP^Q21":
        matches = find_patients(
            session, message.get("QPD-3-2") or message.get("QPD-3-1")
        )
        reply = builders.rsp(message, matches)
        patient_id = matches[0].patient_id if len(matches) == 1 else None
    else:
        if code == "AA" and message.segment("PID") is not None:
            matches = find_patients(session, message.get("PID-3-1"))
            patient_id = matches[0].patient_id if len(matches) == 1 else None
        reply = builders.ack(
            message,
            code,
            (
                "Message accepted."
                if code == "AA"
                else "; ".join(i.message for i in issues)
            ),
            [i.as_dict() for i in issues],
        )
    reply_raw = reply.encode()
    row = Hl7Message(
        direction=Hl7Direction.inbound,
        message_type=(message.message_type or "UNKNOWN")[:20],
        control_id=(control_id or builders.new_control_id())[:64],
        sender=sender[:64],
        receiver=message.get("MSH-5-1") or None,
        raw=message.encode(),
        status=Hl7Status.processed if code == "AA" else Hl7Status.rejected,
        ack_code=code if message.message_type != "QBP^Q21" or code != "AA" else "AA",
        ack_raw=reply_raw,
        last_error=(
            None if code == "AA" else "; ".join(i.message for i in issues)[:2000]
        ),
        patient_id=patient_id,
        trigger="inbound",
        sent_at=_now(),
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
    return reply_raw
