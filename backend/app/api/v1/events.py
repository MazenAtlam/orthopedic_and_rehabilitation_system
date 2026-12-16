"""Real-time sync (B3.1): a Server-Sent Events stream of data-change topics.

Every change in the system is already written to the append-only audit log.
The stream watches it and tells connected browsers *which kind* of data
changed (appointment, order, invoice, ...), so they refetch only those views.
Events carry no patient data: just a topic, the audit id and a time. Patients
only receive events about their own record.

The stream closes after ``timeout`` seconds (max 55, below serverless limits)
and the browser reconnects with ``after`` = the last id it saw.
"""

from __future__ import annotations

import json
import time
from typing import Iterator

from flask import Blueprint, Response, current_app, request, stream_with_context
from sqlalchemy import or_, select
from sqlalchemy.exc import OperationalError

from app.auth import current_actor, load_actor
from app.extensions import db
from app.models import AuditLog

events_bp = Blueprint("events", __name__)
events_bp.before_request(load_actor)

QUIET = ("read", "view", "list", "search", "login", "logout", "token", "export", "lab")


def topic_of(action: str) -> str | None:
    if any(word in action for word in QUIET):
        return None
    return action.split(".")[0].split("_")[0]


@events_bp.get("/events/stream")
def stream() -> Response:
    actor = current_actor()
    after = request.args.get("after", type=int)
    timeout = min(request.args.get("timeout", 55.0, type=float), 55.0)
    interval = current_app.config.get("EVENT_POLL_SECONDS", 2.0)
    engine = db.engine
    if after is None:
        with engine.connect() as c:
            after = (
                c.scalar(
                    select(AuditLog.log_id).order_by(AuditLog.log_id.desc()).limit(1)
                )
                or 0
            )
    query = select(AuditLog.log_id, AuditLog.action, AuditLog.created_at)
    if actor.is_patient:
        query = query.where(
            or_(
                AuditLog.user_id == actor.user_id,
                AuditLog.resource == f"patient/{actor.patient_id}",
                AuditLog.resource.like(f"patient/{actor.patient_id}/%"),
            )
        )

    def generate() -> Iterator[str]:
        last = after
        deadline = time.monotonic() + timeout
        yield f"retry: 3000\nevent: ready\ndata: {json.dumps({'after': last})}\n\n"
        while time.monotonic() < deadline:
            try:
                with engine.connect() as c:
                    rows = c.execute(
                        query.where(AuditLog.log_id > last)
                        .order_by(AuditLog.log_id)
                        .limit(100)
                    ).all()
            except OperationalError:
                # Database unavailable for now: end this stream; the browser
                # reconnects after `retry` with the last id it saw.
                return
            for row in rows:
                last = row.log_id
                topic = topic_of(row.action)
                if topic:
                    body = {
                        "id": row.log_id,
                        "topic": topic,
                        "at": row.created_at.isoformat(),
                    }
                    yield (
                        f"id: {row.log_id}\nevent: "
                        f"change\ndata: {json.dumps(body)}\n\n"
                    )
            yield ": keep-alive\n\n"
            time.sleep(interval)

    response = Response(stream_with_context(generate()), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response
