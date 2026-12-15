"""B3.1 real-time sync: changes appear on the event stream, scoped per patient."""

from __future__ import annotations

import json


def read_events(client, headers, after):
    response = client.get(
        "/api/v1/events/stream",
        headers=headers,
        query_string={"after": after, "timeout": 0.3},
        buffered=True,
    )
    assert response.status_code == 200
    assert response.mimetype == "text/event-stream"
    events = []
    for block in response.get_data(as_text=True).split("\n\n"):
        lines = dict(
            line.split(": ", 1)
            for line in block.splitlines()
            if ": " in line and not line.startswith(":")
        )
        if lines.get("event") == "change":
            events.append(json.loads(lines["data"]))
    return events


def test_change_events_reach_staff_and_only_the_right_patient(
    app, client, tokens, people
):
    app.config["EVENT_POLL_SECONDS"] = 0.05
    from app.models import AuditLog
    from sqlalchemy import func, select

    from app.extensions import db

    with app.app_context():
        start = db.session.scalar(select(func.max(AuditLog.log_id)))
    note = client.post(
        f"/api/v1/patients/{people[1]}/notes",
        headers=tokens["staff"],
        json={"subjective": "Stream test", "assessment": "ok", "plan": "none"},
    )
    assert note.status_code == 201
    staff_events = read_events(client, tokens["staff"], start)
    assert staff_events and all(
        "topic" in e and set(e) == {"id", "topic", "at"} for e in staff_events
    )
    # people[1] belongs to the "other" patient account, not "patient".
    assert read_events(client, tokens["patient"], start) == []
