"""Structural validation of HL7 v2.5 messages (7.20: validate before accepting).

Errors map to the HL7 table 0357 codes used in ERR-3 and decide the ACK:
``AR`` (reject) for an unsupported version/type or a broken header,
``AE`` (error) for missing required content.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.hl7.message import Message

SUPPORTED_VERSION = "2.5"

# Message structure: required segments in order (others may appear between them).
STRUCTURES: dict[str, list[str]] = {
    "ADT^A01": ["MSH", "EVN", "PID", "PV1"],
    "ADT^A02": ["MSH", "EVN", "PID", "PV1"],
    "ADT^A03": ["MSH", "EVN", "PID", "PV1"],
    "ADT^A04": ["MSH", "EVN", "PID", "PV1"],
    "ADT^A08": ["MSH", "EVN", "PID", "PV1"],
    "ORM^O01": ["MSH", "PID", "ORC", "OBR"],
    "ORU^R01": ["MSH", "PID", "OBR", "OBX"],
    "SIU^S12": ["MSH", "SCH", "PID", "AIS"],
    "SIU^S13": ["MSH", "SCH", "PID", "AIS"],
    "SIU^S15": ["MSH", "SCH", "PID", "AIS"],
    "QBP^Q21": ["MSH", "QPD", "RCP"],
    "RSP^K21": ["MSH", "MSA", "QAK", "QPD"],
    "ACK": ["MSH", "MSA"],
}

# Fields that must have a value: (position, label).
REQUIRED: dict[str, list[tuple[str, str]]] = {
    "MSH": [
        ("MSH-7", "message date/time"),
        ("MSH-9-1", "message type"),
        ("MSH-10", "control ID"),
        ("MSH-11", "processing ID"),
        ("MSH-12", "version"),
    ],
    "PID": [("PID-3-1", "patient identifier"), ("PID-5-1", "family name")],
    "PV1": [("PV1-2", "patient class")],
    "ORC": [("ORC-1", "order control"), ("ORC-2-1", "placer order number")],
    "OBR": [("OBR-4-1", "service identifier")],
    "OBX": [
        ("OBX-2", "value type"),
        ("OBX-3-1", "observation identifier"),
        ("OBX-11", "result status"),
    ],
    "SCH": [("SCH-1-1", "placer appointment ID")],
    "MSA": [("MSA-1", "acknowledgment code"), ("MSA-2", "acknowledged control ID")],
    "QPD": [("QPD-1-1", "query name"), ("QPD-2", "query tag")],
}

_TS = re.compile(
    r"^\d{4}(\d{2}(\d{2}(\d{2}(\d{2}(\d{2}(\.\d{1,4})?)?)?)?)?)?([+-]\d{4})?$"
)


@dataclass
class Issue:
    level: str  # "reject" or "error"
    code: str  # HL7 table 0357
    location: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "level": self.level,
            "code": self.code,
            "location": self.location,
            "message": self.message,
        }


def validate(msg: Message) -> list[Issue]:
    issues: list[Issue] = []
    if msg.get("MSH-12-1") != SUPPORTED_VERSION:
        issues.append(
            Issue(
                "reject",
                "203",
                "MSH-12",
                (
                    f"Version {msg.get('MSH-12-1') or '(none)'} "
                    f"is not supported; send {SUPPORTED_VERSION}."
                ),
            )
        )
    kind = msg.message_type
    structure = STRUCTURES.get(kind)
    if structure is None:
        issues.append(
            Issue(
                "reject",
                "200",
                "MSH-9",
                f"Message type {kind or '(none)'} is not supported.",
            )
        )
        structure = ["MSH"]
    if msg.get("MSH-11-1") not in ("P", "T", "D"):
        issues.append(
            Issue("error", "202", "MSH-11", "Processing ID must be P, T or D.")
        )

    names = [s.name for s in msg.segments]
    cursor = 0
    for required in structure:
        try:
            cursor = names.index(required, cursor) + 1
        except ValueError:
            issues.append(
                Issue(
                    "error",
                    "100",
                    required,
                    f"Required segment {required} is missing or out of order.",
                )
            )

    for seg_name, fields in REQUIRED.items():
        for occurrence, _seg in enumerate(msg.all(seg_name), start=1):
            for position, label in fields:
                pos = (
                    position
                    if occurrence == 1
                    else position.replace(seg_name, f"{seg_name}[{occurrence}]", 1)
                )
                if not msg.get(pos):
                    issues.append(
                        Issue(
                            "error",
                            "101",
                            position,
                            f"Required field {position} ({label}) is empty.",
                        )
                    )

    for position in ("MSH-7", "PID-7", "OBR-7", "OBX-14", "EVN-2"):
        value = msg.get(position) if msg.segment(position[:3]) else ""
        if value and not _TS.match(value):
            issues.append(
                Issue(
                    "error",
                    "102",
                    position,
                    f"{position} is not an HL7 date/time (YYYYMMDD[HHMM[SS]]).",
                )
            )
    sex = msg.get("PID-8") if msg.segment("PID") else ""
    if sex and sex not in ("M", "F", "O", "U", "A", "N"):
        issues.append(
            Issue(
                "error",
                "103",
                "PID-8",
                "Administrative sex must use HL7 table 0001 (M, F, O, U, A, N).",
            )
        )
    for index, obx in enumerate(msg.all("OBX"), start=1):
        if obx.get(2) == "NM" and obx.get(5):
            try:
                float(obx.get(5))
            except ValueError:
                issues.append(
                    Issue(
                        "error",
                        "102",
                        f"OBX[{index}]-5",
                        "A numeric (NM) result must be a number.",
                    )
                )
    return issues


def ack_code(issues: list[Issue]) -> str:
    if any(i.level == "reject" for i in issues):
        return "AR"
    if issues:
        return "AE"
    return "AA"
