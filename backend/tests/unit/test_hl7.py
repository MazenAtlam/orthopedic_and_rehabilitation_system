"""HL7 v2.5 parser/builder, validation and MLLP (M4: 7.13-7.23)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace as NS

import pytest

from app.hl7 import builders, parse
from app.hl7.message import Hl7ParseError, escape, unescape
from app.hl7.mllp import MllpServer, frame, send, unframe
from app.hl7.validate import ack_code, validate

PATIENT = NS(
    patient_id=7,
    full_name="Nour Ahmed Example",
    birth_date=date(1993, 3, 12),
    gender=NS(value="female"),
    phone="01000000101",
    address="1 Demo St | Cairo",
    national_id="29303120100011",
    emergency_contact="Hoda Example - 01000000201",
)


def test_escape_round_trip():
    text = "a|b^c~d&e\\f"
    assert escape(text) == "a\\F\\b\\S\\c\\R\\d\\T\\e\\E\\f"
    assert unescape(escape(text)) == text
    assert unescape("x\\X41\\y") == "xAy"


def test_adt_a04_fields_and_positions():
    msg = parse(builders.adt("A04", PATIENT).encode())
    assert msg.message_type == "ADT^A04"
    assert msg.get("MSH-1") == "|" and msg.get("MSH-2") == "^~\\&"
    assert msg.get("MSH-9-3") == "ADT_A01"
    assert msg.get("MSH-12") == "2.5"
    assert msg.get("PID-3-1") == "P000007"
    assert msg.get("PID-3[2]-1") == "29303120100011"
    assert (msg.get("PID-5-1"), msg.get("PID-5-2")) == ("Example", "Nour Ahmed")
    assert msg.get("PID-7") == "19930312" and msg.get("PID-8") == "F"
    assert (
        msg.get("PID-11-1") == "1 Demo St | Cairo"
    )  # escaped on the wire, restored here
    assert msg.get("NK1-2-1") == "Hoda Example" and msg.get("NK1-5-1") == "01000000201"
    assert [s.name for s in msg.segments] == ["MSH", "EVN", "PID", "NK1", "PV1"]
    assert validate(msg) == []


@pytest.mark.parametrize(
    "build",
    [
        lambda: builders.adt("A08", PATIENT),
        lambda: builders.adt(
            "A01",
            PATIENT,
            patient_class="I",
            location="WARD-2",
            admit=datetime(2026, 12, 1, tzinfo=timezone.utc),
        ),
        lambda: builders.orm(
            PATIENT,
            {
                "placer": "ORD1",
                "code": "36554-4",
                "name": "XR Knee",
                "accession": "ACC1",
                "section": "RAD",
                "priority": "S",
            },
        ),
        lambda: builders.oru(
            PATIENT,
            {"code": "18748-4", "name": "Imaging"},
            [
                {
                    "type": "NM",
                    "code": "PAIN",
                    "name": "Pain",
                    "value": 4,
                    "units": "{score}",
                }
            ],
        ),
        lambda: builders.siu(
            "S13",
            NS(
                appointment_id=3,
                start_time=datetime(2026, 12, 20, 9, tzinfo=timezone.utc),
                end_time=datetime(2026, 12, 20, 9, 30, tzinfo=timezone.utc),
                type=NS(value="therapy"),
                status=NS(value="booked"),
            ),
            PATIENT,
        ),
        lambda: builders.qbp("P000007"),
    ],
)
def test_every_builder_produces_a_valid_message(build):
    msg = parse(build().encode())
    assert validate(msg) == [], msg.encode()


def test_orm_puts_order_fields_in_the_right_places():
    msg = parse(
        builders.orm(
            PATIENT,
            {
                "placer": "ORD1",
                "code": "c",
                "name": "n",
                "accession": "ACC1",
                "section": "RAD",
                "priority": "S",
                "indication": "Knee pain",
            },
        ).encode()
    )
    assert msg.get("ORC-1") == "NW" and msg.get("ORC-2-1") == "ORD1"
    assert msg.get("OBR-4-2") == "n"
    assert msg.get("OBR-13") == "Knee pain"
    assert msg.get("OBR-18") == "ACC1"
    assert msg.get("OBR-24") == "RAD"
    assert msg.get("OBR-27-6") == "S"


def test_validation_codes():
    good = builders.adt("A04", PATIENT).encode()
    assert ack_code(validate(parse(good.replace("|2.5|", "|2.3|", 1)))) == "AR"
    assert (
        ack_code(validate(parse(good.replace("ADT^A04^ADT_A01", "ZZZ^Z01", 1)))) == "AR"
    )
    missing_pid3 = parse(
        good.replace("P000007^^^HCIS^MR~", "", 1).replace(
            "29303120100011^^^EG-CSO^NI", "", 1
        )
    )
    issues = validate(missing_pid3)
    assert ack_code(issues) == "AE" and any(i.location == "PID-3-1" for i in issues)
    bad_sex = parse(good.replace("|19930312|F|", "|19930312|X|", 1))
    assert any(i.location == "PID-8" for i in validate(bad_sex))
    no_pv1 = parse("\r".join(s for s in good.split("\r") if not s.startswith("PV1")))
    assert any("PV1" in i.message for i in validate(no_pv1))


def test_parse_errors_and_line_endings():
    with pytest.raises(Hl7ParseError):
        parse("PID|1")
    msg = parse(builders.qbp("P1").encode().replace("\r", "\r\n"))
    assert msg.message_type == "QBP^Q21"


def test_tree_names_fields():
    tree = parse(builders.adt("A04", PATIENT).encode()).to_tree()
    pid = next(s for s in tree if s["segment"] == "PID")
    assert pid["description"] == "Patient identification"
    name = next(f for f in pid["fields"] if f["position"] == "PID-5")
    assert name["name"] == "Patient name" and name["components"][:2] == [
        "Example",
        "Nour Ahmed",
    ]


def test_ack_and_rsp():
    query = parse(builders.qbp("P000007", tag="T1").encode())
    rsp = parse(builders.rsp(query, [PATIENT]).encode())
    assert rsp.message_type == "RSP^K21"
    assert (rsp.get("MSA-1"), rsp.get("MSA-2"), rsp.get("QAK-1"), rsp.get("QAK-2")) == (
        "AA",
        query.control_id,
        "T1",
        "OK",
    )
    assert rsp.get("PID-3-1") == "P000007"
    assert parse(builders.rsp(query, []).encode()).get("QAK-2") == "NF"
    ack = parse(
        builders.ack(
            query,
            "AE",
            "bad",
            [{"code": "101", "location": "PID-3", "message": "empty"}],
        ).encode()
    )
    assert ack.get("MSA-1") == "AE" and ack.get("ERR-3-1") == "101"


def test_mllp_framing_and_round_trip():
    assert frame("MSH|x\r") == b"\x0bMSH|x\r\x1c\x0d"
    assert unframe(frame("abc")) == "abc"
    server = MllpServer(
        "127.0.0.1", 0, lambda raw: builders.ack(parse(raw), "AA").encode()
    ).start()
    try:
        message = builders.adt("A04", PATIENT)
        reply = parse(send("127.0.0.1", server.port, message.encode()))
        assert reply.get("MSA-1") == "AA" and reply.get("MSA-2") == message.control_id
    finally:
        server.stop()
