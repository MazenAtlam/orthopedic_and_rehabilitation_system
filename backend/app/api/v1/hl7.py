"""HL7 v2.5 Message Inspector and Retry & Replay Center (7.49, B3.4)."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, jsonify, request
from sqlalchemy import func, select

from app.auth import current_actor, load_actor, require_roles
from app.errors import ApiError
from app.extensions import db
from app.hl7 import outbox
from app.hl7.message import Hl7ParseError, parse
from app.hl7.validate import validate
from app.models import Hl7Direction, Hl7Message, Hl7Status, UserRole
from app.utils.common import audit

hl7_bp = Blueprint("hl7", __name__, url_prefix="/hl7")
hl7_bp.before_request(load_actor)

MAX_RAW = 200_000


def _summary(row: Hl7Message) -> dict[str, Any]:
    return {
        "message_id": row.message_id,
        "direction": row.direction.value,
        "message_type": row.message_type,
        "control_id": row.control_id,
        "sender": row.sender,
        "receiver": row.receiver,
        "status": row.status.value,
        "ack_code": row.ack_code,
        "attempts": row.attempts,
        "next_attempt_at": (
            row.next_attempt_at.isoformat() if row.next_attempt_at else None
        ),
        "last_error": row.last_error,
        "patient_id": row.patient_id,
        "trigger": row.trigger,
        "replay_of": row.replay_of,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
    }


def _inspect(raw: str) -> dict[str, Any]:
    message = parse(raw)
    return {
        "message_type": message.message_type,
        "control_id": message.control_id,
        "version": message.get("MSH-12"),
        "segments": message.to_tree(),
        "issues": [i.as_dict() for i in validate(message)],
    }


def _get(message_id: int) -> Hl7Message:
    row = db.session.get(Hl7Message, message_id)
    if row is None:
        raise ApiError(404, "not_found", "Message not found.")
    return row


@hl7_bp.get("/messages")
@require_roles(UserRole.admin, UserRole.staff)
def list_messages() -> Response:
    statement = select(Hl7Message)
    for name, column, enum in (
        ("direction", Hl7Message.direction, Hl7Direction),
        ("status", Hl7Message.status, Hl7Status),
    ):
        value = request.args.get(name)
        if value:
            try:
                statement = statement.where(column == enum(value))
            except ValueError as exc:
                raise ApiError(422, "value", f"Unknown {name}.") from exc
    kind = request.args.get("type")
    if kind:
        statement = statement.where(Hl7Message.message_type.ilike(f"{kind[:20]}%"))
    patient = request.args.get("patient_id")
    if patient and patient.isdigit():
        statement = statement.where(Hl7Message.patient_id == int(patient))
    limit = min(int(request.args.get("limit", "100") or 100), 500)
    rows = db.session.scalars(
        statement.order_by(Hl7Message.message_id.desc()).limit(limit)
    ).all()
    return jsonify([_summary(r) for r in rows])


@hl7_bp.get("/stats")
@require_roles(UserRole.admin, UserRole.staff)
def stats() -> Response:
    rows = db.session.execute(
        select(Hl7Message.direction, Hl7Message.status, func.count()).group_by(
            Hl7Message.direction, Hl7Message.status
        )
    ).all()
    out: dict[str, dict[str, int]] = {"outbound": {}, "inbound": {}}
    for direction, status, count in rows:
        out[direction.value][status.value] = int(count)
    target = outbox.gateway()
    return jsonify(
        {"counts": out, "receiver": f"{target[0]}:{target[1]}" if target else None}
    )


@hl7_bp.get("/messages/<int:message_id>")
@require_roles(UserRole.admin, UserRole.staff)
def get_message(message_id: int) -> Response:
    row = _get(message_id)
    detail = _summary(row) | {"raw": row.raw, "ack_raw": row.ack_raw}
    try:
        detail["parsed"] = _inspect(row.raw)
        detail["ack_parsed"] = (
            _inspect(row.ack_raw)["segments"] if row.ack_raw else None
        )
    except Hl7ParseError as exc:
        detail["parsed"] = {"error": str(exc)}
    audit(db.session, "hl7.message.view", f"hl7_message/{message_id}")
    db.session.commit()
    return jsonify(detail)


@hl7_bp.post("/messages/<int:message_id>/retry")
@require_roles(UserRole.admin)
def retry_message(message_id: int) -> Response:
    row = _get(message_id)
    if row.direction is not Hl7Direction.outbound or row.status is Hl7Status.sent:
        raise ApiError(409, "conflict", "Only unsent outbound messages can be retried.")
    outbox.retry(db.session(), row)
    audit(db.session, "hl7.message.retry", f"hl7_message/{message_id}")
    db.session.commit()
    return jsonify(_summary(row))


@hl7_bp.post("/messages/<int:message_id>/replay")
@require_roles(UserRole.admin)
def replay_message(message_id: int) -> tuple[Response, int]:
    row = _get(message_id)
    if row.direction is not Hl7Direction.outbound:
        raise ApiError(409, "conflict", "Only outbound messages can be replayed.")
    copy = outbox.replay(db.session(), row)
    audit(db.session, "hl7.message.replay", f"hl7_message/{message_id}")
    db.session.commit()
    return jsonify(_summary(copy)), 201


@hl7_bp.post("/dispatch")
@require_roles(UserRole.admin)
def dispatch() -> Response:
    if outbox.gateway() is None:
        raise ApiError(
            409,
            "not_configured",
            "No HL7 receiver is configured (HL7_GATEWAY_HOST/PORT).",
        )
    sent = outbox.dispatch_pending(db.session(), limit=100)
    return jsonify({"attempted": sent})


def _raw_from_body() -> str:
    payload = request.get_json(silent=True)
    raw = payload.get("raw") if isinstance(payload, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        raise ApiError(422, "value", "Send the HL7 message text as 'raw'.")
    if len(raw) > MAX_RAW:
        raise ApiError(413, "too_large", "The message is too large.")
    return raw.replace("\r\n", "\r").replace("\n", "\r")


@hl7_bp.post("/inspect")
@require_roles(UserRole.admin, UserRole.staff)
def inspect_message() -> Response:
    """Parse and validate pasted text without storing it."""
    raw = _raw_from_body()
    try:
        return jsonify(_inspect(raw))
    except Hl7ParseError as exc:
        raise ApiError(422, "hl7_parse", str(exc)) from exc


@hl7_bp.post("/inbound")
@require_roles(UserRole.admin)
def receive_message() -> Response:
    """HTTP route into the same handler the MLLP listener uses (demo/testing)."""
    raw = _raw_from_body()
    reply = outbox.handle_inbound(db.session(), raw)
    audit(db.session, "hl7.message.receive", f"user/{current_actor().user_id}")
    db.session.commit()
    return jsonify({"reply": reply, "parsed": _inspect(reply)})
