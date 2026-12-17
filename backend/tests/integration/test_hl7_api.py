"""HL7 v2.5 interface end to end: triggers, MLLP delivery, retry/replay, inbound."""

from __future__ import annotations

import socket

import pytest

from app.hl7 import builders, parse
from app.hl7.mllp import MllpServer


@pytest.fixture()
def receiver(app, monkeypatch):
    """A fake RIS/LIS on a free port that ACKs AA (or AE for ORM)."""
    received: list[str] = []

    def handle(raw: str) -> str:
        received.append(raw)
        msg = parse(raw)
        return builders.ack(
            msg, "AE" if msg.message_type == "ORM^O01" else "AA"
        ).encode()

    server = MllpServer("127.0.0.1", 0, handle).start()
    monkeypatch.setitem(app.config, "HL7_GATEWAY_HOST", "127.0.0.1")
    monkeypatch.setitem(app.config, "HL7_GATEWAY_PORT", server.port)
    yield received
    server.stop()


def messages(client, tokens, **query):
    resp = client.get(
        "/api/v1/hl7/messages", headers=tokens["admin"], query_string=query
    )
    assert resp.status_code == 200, resp.json
    return resp.json


def test_profile_update_sends_adt_a08_and_is_acknowledged(
    client, tokens, people, receiver
):
    patient_id = people[0]
    resp = client.put(
        f"/api/v1/patients/{patient_id}",
        headers=tokens["staff"],
        json={"address": "5 Demo Street, Giza"},
    )
    assert resp.status_code == 200, resp.json
    rows = messages(client, tokens, type="ADT^A08", patient_id=patient_id)
    assert rows and rows[0]["status"] == "sent" and rows[0]["ack_code"] == "AA"
    sent = parse(receiver[-1])
    assert sent.message_type == "ADT^A08"
    assert sent.get("PID-11-1") == "5 Demo Street, Giza"

    detail = client.get(
        f"/api/v1/hl7/messages/{rows[0]['message_id']}", headers=tokens["staff"]
    ).json
    assert detail["parsed"]["issues"] == []
    assert any(s["segment"] == "PID" for s in detail["parsed"]["segments"])
    assert detail["ack_parsed"][1]["segment"] == "MSA"


def test_unreachable_receiver_is_retried_then_replayed(
    app, client, tokens, people, monkeypatch
):
    with socket.socket() as probe:  # a port with nobody listening
        probe.bind(("127.0.0.1", 0))
        dead_port = probe.getsockname()[1]
    monkeypatch.setitem(app.config, "HL7_GATEWAY_HOST", "127.0.0.1")
    monkeypatch.setitem(app.config, "HL7_GATEWAY_PORT", dead_port)
    monkeypatch.setitem(app.config, "HL7_TIMEOUT_SECONDS", 1)
    patient_id = people[1]
    client.put(
        f"/api/v1/patients/{patient_id}",
        headers=tokens["staff"],
        json={"address": "7 Retry Road"},
    )
    row = messages(client, tokens, type="ADT^A08", patient_id=patient_id)[0]
    assert (
        row["status"] == "retrying" and row["attempts"] == 1 and row["next_attempt_at"]
    )
    assert "Delivery failed" in row["last_error"]

    # The receiver comes back: a manual retry delivers the same control ID.
    server = MllpServer(
        "127.0.0.1", 0, lambda raw: builders.ack(parse(raw), "AA").encode()
    ).start()
    try:
        monkeypatch.setitem(app.config, "HL7_GATEWAY_PORT", server.port)
        assert (
            client.post(
                f"/api/v1/hl7/messages/{row['message_id']}/retry",
                headers=tokens["staff"],
            ).status_code
            == 403
        )
        retried = client.post(
            f"/api/v1/hl7/messages/{row['message_id']}/retry", headers=tokens["admin"]
        ).json
        assert retried["status"] == "sent" and retried["attempts"] == 2
        assert retried["control_id"] == row["control_id"]
        replay = client.post(
            f"/api/v1/hl7/messages/{row['message_id']}/replay", headers=tokens["admin"]
        )
        assert replay.status_code == 201
        assert replay.json["replay_of"] == row["message_id"]
        assert replay.json["control_id"] != row["control_id"]
        assert replay.json["status"] == "sent"
    finally:
        server.stop()


def test_messages_are_logged_without_a_receiver(client, tokens, people):
    patient_id = people[0]
    client.put(
        f"/api/v1/patients/{patient_id}",
        headers=tokens["staff"],
        json={"address": "9 Queue Lane"},
    )
    row = messages(client, tokens, type="ADT^A08", patient_id=patient_id)[0]
    assert row["status"] == "pending" and row["attempts"] == 0
    stats = client.get("/api/v1/hl7/stats", headers=tokens["admin"]).json
    assert stats["receiver"] is None and stats["counts"]["outbound"]["pending"] >= 1
    assert (
        client.post("/api/v1/hl7/dispatch", headers=tokens["admin"]).status_code == 409
    )


def test_inbound_query_returns_rsp_and_duplicates_get_the_same_answer(
    client, tokens, people
):
    mrn = f"MRN{people[0]:07d}"
    query = builders.qbp(mrn, tag="Q1").encode()
    first = client.post(
        "/api/v1/hl7/inbound", headers=tokens["admin"], json={"raw": query}
    )
    assert first.status_code == 200, first.json
    rsp = parse(first.json["reply"])
    assert rsp.message_type == "RSP^K21" and rsp.get("QAK-2") == "OK"
    assert rsp.get("PID-3-1") == mrn  # the permanent MRN identifies the patient
    again = client.post(
        "/api/v1/hl7/inbound", headers=tokens["admin"], json={"raw": query}
    )
    assert again.json["reply"] == first.json["reply"]
    inbound = messages(client, tokens, direction="inbound", type="QBP")
    assert len([m for m in inbound if m["control_id"] == parse(query).control_id]) == 1

    unknown = client.post(
        "/api/v1/hl7/inbound",
        headers=tokens["admin"],
        json={"raw": builders.qbp("P999999").encode()},
    )
    assert parse(unknown.json["reply"]).get("QAK-2") == "NF"
    bad = builders.adt("A04", _Patient(people[0])).encode().replace("|2.5|", "|2.3|", 1)
    rejected = client.post(
        "/api/v1/hl7/inbound", headers=tokens["admin"], json={"raw": bad}
    )
    assert parse(rejected.json["reply"]).get("MSA-1") == "AR"


def test_inspector_and_access_rules(client, tokens):
    pasted = (
        "MSH|^~\\&|LAB|X|HCIS_EMR|Y|20261215||ORU^R01^ORU_R01|L1|P|2.5\n"
        "PID|1||P000001^^^HCIS^MR||Doe^Jane\n"
        "OBR|1|||GLU^Glucose^L\n"
        "OBX|1|NM|2345-7^Glucose^LN||abc|mg/dL|||||F"
    )
    resp = client.post(
        "/api/v1/hl7/inspect", headers=tokens["staff"], json={"raw": pasted}
    )
    assert resp.status_code == 200, resp.json
    assert resp.json["message_type"] == "ORU^R01"
    assert any(i["location"] == "OBX[1]-5" for i in resp.json["issues"])
    assert (
        client.post(
            "/api/v1/hl7/inspect", headers=tokens["staff"], json={"raw": "nonsense"}
        ).status_code
        == 422
    )
    assert (
        client.get("/api/v1/hl7/messages", headers=tokens["patient"]).status_code == 403
    )
    assert (
        client.post(
            "/api/v1/hl7/inbound", headers=tokens["staff"], json={"raw": pasted}
        ).status_code
        == 403
    )


class _Patient:
    def __init__(self, patient_id: int):
        from datetime import date

        self.patient_id = patient_id
        self.full_name = "Demo Patient"
        self.birth_date = date(1990, 1, 1)
        self.gender = "female"
        self.phone = None
        self.address = None
        self.national_id = None
        self.emergency_contact = None
