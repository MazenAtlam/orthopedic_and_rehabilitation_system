"""Builders for the HL7 v2.5 messages this EMR sends and answers.

| Event in the EMR                         | Message      |
|------------------------------------------|--------------|
| Patient registered                       | ADT^A04      |
| Patient demographics updated             | ADT^A08      |
| Admission / transfer / discharge         | ADT^A01/A02/A03 |
| Imaging or lab order placed              | ORM^O01      |
| Final result (radiology report, lab)     | ORU^R01      |
| Appointment booked / rescheduled / cancelled | SIU^S12/S13/S15 |
| Patient query from another system        | QBP^Q21 → RSP^K21 |
| Any received message                     | ACK (AA/AE/AR) |

Builders take plain objects (ORM rows or simple namespaces) and read only the
attributes they need, so they are easy to test without a database.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from app.hl7.message import Message, segment

SENDING_APP = ["HCIS_EMR", "", ""]
SENDING_FACILITY = ["CU_ORTHO_REHAB", "", ""]
ASSIGNING_AUTHORITY = "HCIS"


@dataclass
class Party:
    application: str = "HCIS_RIS_LIS"
    facility: str = "CU_ORTHO_REHAB"


def at(name: str, values: dict[int, Any]) -> Any:
    """Build a segment from {field number: value}; unset fields stay empty."""
    last = max(values) if values else 0
    return segment(name, *[values.get(n) for n in range(1, last + 1)])


def ts(value: datetime | date | None = None) -> str:
    """HL7 DTM: YYYYMMDDHHMMSS (UTC) or YYYYMMDD for dates."""
    if value is None:
        value = datetime.now(timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc)
        return value.strftime("%Y%m%d%H%M%S")
    return value.strftime("%Y%m%d")


def new_control_id() -> str:
    return uuid.uuid4().hex[:20].upper()


def msh(
    kind: str,
    structure: str,
    control_id: str | None = None,
    to: Party | None = None,
    processing: str = "P",
) -> Any:
    code, event = kind.split("^") if "^" in kind else (kind, "")
    to = to or Party()
    return segment(
        "MSH",
        SENDING_APP,
        SENDING_FACILITY,
        [to.application, "", ""],
        [to.facility, "", ""],
        ts(),
        None,
        [code, event, structure] if event else [code, "", structure],
        control_id or new_control_id(),
        processing,
        "2.5",
        None,
        None,
        "AL",
        "NE",
    )


_SEX = {"male": "M", "female": "F", "other": "O"}


def patient_identifier(patient: Any) -> str:
    mrn = getattr(patient, "mrn", None)
    return mrn or f"P{patient.patient_id:06d}"


def pid(patient: Any) -> Any:
    name = (patient.full_name or "").split()
    family = name[-1] if name else ""
    given = " ".join(name[:-1]) if len(name) > 1 else ""
    gender = getattr(patient.gender, "value", patient.gender)
    ids = [[patient_identifier(patient), "", "", ASSIGNING_AUTHORITY, "MR"]]
    if getattr(patient, "national_id", None):
        ids.append([patient.national_id, "", "", "EG-CSO", "NI"])
    return segment(
        "PID",
        "1",
        None,
        ids,
        None,
        [family, given],
        None,
        ts(patient.birth_date) if patient.birth_date else None,
        _SEX.get(str(gender), "U"),
        None,
        None,
        [patient.address or "", "", "", "", "", "EGY"] if patient.address else None,
        None,
        [patient.phone or "", "PRN", "PH"] if patient.phone else None,
        None,
        None,
        None,
        None,
        None,
        patient.national_id or None,
    )


def nk1(patient: Any) -> Any | None:
    contact = getattr(patient, "emergency_contact", None)
    if not contact:
        return None
    name, _, phone = contact.partition(" - ")
    return segment(
        "NK1",
        "1",
        [name.strip()],
        ["EMC", "Emergency contact", "HL70131"],
        None,
        [phone.strip(), "PRN", "PH"] if phone else None,
    )


def pv1(
    patient_class: str = "O",
    attending: Any | None = None,
    visit_number: str | None = None,
    location: str | None = None,
    admit: datetime | None = None,
    discharge: datetime | None = None,
) -> Any:
    doctor = (
        [str(attending.staff_id), *_split_name(attending.full_name)]
        if attending
        else None
    )
    values: list[Any] = [
        "1",
        patient_class,
        [location or "ORTHO-OPD"],
        None,
        None,
        None,
        doctor,
    ]
    values += [None] * 11 + [[visit_number] if visit_number else None]
    values += [None] * 24 + [
        ts(admit) if admit else None,
        ts(discharge) if discharge else None,
    ]
    return segment("PV1", *values)


def _split_name(full: str) -> list[str]:
    parts = (full or "").split()
    return [parts[-1] if parts else "", " ".join(parts[:-1])]


def evn(event: str) -> Any:
    return segment("EVN", event, ts())


def adt(
    event: str,
    patient: Any,
    *,
    patient_class: str = "O",
    attending: Any | None = None,
    visit_number: str | None = None,
    location: str | None = None,
    admit: datetime | None = None,
    discharge: datetime | None = None,
    rehab: dict[str, Any] | None = None,
    to: Party | None = None,
) -> Message:
    """ADT^A01/A02/A03/A04/A08 (structure ADT_A01; A04/A08 reuse it in 2.5)."""
    structure = "ADT_A03" if event == "A03" else "ADT_A01"
    segs = [msh(f"ADT^{event}", structure, to=to), evn(event), pid(patient)]
    contact = nk1(patient)
    if contact is not None:
        segs.append(contact)
    segs.append(pv1(patient_class, attending, visit_number, location, admit, discharge))
    if rehab:
        segs.append(zrh(rehab))
    return Message(segs)


def zrh(rehab: dict[str, Any]) -> Any:
    """ZRH: site-defined rehabilitation details (documented in docs/hl7)."""
    return segment(
        "ZRH",
        "1",
        str(rehab.get("plan_id") or ""),
        str(rehab.get("goal") or ""),
        str(rehab.get("sessions_completed") or ""),
        str(rehab.get("pain_score") if rehab.get("pain_score") is not None else ""),
        str(rehab.get("rom_degrees") if rehab.get("rom_degrees") is not None else ""),
    )


def orm(
    patient: Any, order: dict[str, Any], *, control: str = "NW", to: Party | None = None
) -> Message:
    """ORM^O01: new (NW), cancel (CA) or status change (SC) of an order."""
    service = [order["code"], order["name"], order.get("coding_system", "L")]
    provider = [
        str(order.get("provider_id") or ""),
        *_split_name(order.get("provider_name") or ""),
    ]
    return Message(
        [
            msh("ORM^O01", "ORM_O01", to=to),
            pid(patient),
            pv1("O"),
            segment(
                "ORC",
                control,
                [order["placer"], "HCIS_EMR"],
                [order.get("filler") or ""],
                None,
                order.get("status") or None,
                None,
                None,
                None,
                ts(),
                None,
                None,
                provider,
            ),
            at(
                "OBR",
                {
                    1: "1",
                    2: [order["placer"], "HCIS_EMR"],
                    3: [order.get("filler") or ""],
                    4: service,
                    7: ts(order.get("requested_at")),
                    13: order.get("indication") or None,
                    16: provider,
                    18: order.get("accession") or None,
                    24: order.get("section") or None,
                    27: [None, None, None, None, None, order.get("priority", "R")],
                },
            ),
        ]
    )


def oru(
    patient: Any,
    request: dict[str, Any],
    observations: list[dict[str, Any]],
    *,
    status: str = "F",
    to: Party | None = None,
) -> Message:
    """ORU^R01 with one OBR and one OBX per observation (NM, ST, TX or CWE)."""
    segs = [
        msh("ORU^R01", "ORU_R01", to=to),
        pid(patient),
        at(
            "OBR",
            {
                1: "1",
                2: [request.get("placer") or "", "HCIS_EMR"],
                3: [request.get("filler") or "", "HCIS_EMR"],
                4: [
                    request["code"],
                    request["name"],
                    request.get("coding_system", "L"),
                ],
                7: ts(request.get("observed_at")),
                18: request.get("accession") or None,
                24: request.get("section") or None,
                25: status,
                32: [request["interpreter"]] if request.get("interpreter") else None,
            },
        ),
    ]
    for index, obs in enumerate(observations, start=1):
        segs.append(
            segment(
                "OBX",
                str(index),
                obs.get("type", "ST"),
                [obs["code"], obs["name"], obs.get("coding_system", "L")],
                obs.get("sub_id") or None,
                str(obs["value"]) if obs.get("value") is not None else "",
                [obs["units"], obs["units"], "UCUM"] if obs.get("units") else None,
                obs.get("range") or None,
                obs.get("flag") or None,
                None,
                None,
                obs.get("status", status),
                None,
                None,
                ts(obs.get("observed_at")),
                None,
                [obs.get("observer") or ""] if obs.get("observer") else None,
            )
        )
    return Message(segs)


_SIU_REASON = {"S12": "Booked", "S13": "Rescheduled", "S15": "Cancelled"}


def siu(
    event: str,
    appointment: Any,
    patient: Any,
    staff: Any | None = None,
    *,
    to: Party | None = None,
) -> Message:
    """SIU^S12/S13/S15 for an appointment."""
    minutes = int((appointment.end_time - appointment.start_time).total_seconds() // 60)
    kind = getattr(appointment.type, "value", appointment.type)
    status = getattr(appointment.status, "value", appointment.status)
    segs = [
        msh(f"SIU^{event}", "SIU_S12", to=to),
        segment(
            "SCH",
            [str(appointment.appointment_id), "HCIS_EMR"],
            [str(appointment.appointment_id), "HCIS_EMR"],
            None,
            None,
            None,
            [event, _SIU_REASON[event]],
            [kind, str(kind).title()],
            None,
            str(minutes),
            "min",
            [
                "",
                "",
                str(minutes),
                ts(appointment.start_time),
                ts(appointment.end_time),
            ],
            *([None] * 13),
            (
                "Cancelled"
                if event == "S15"
                else ("Complete" if status == "completed" else "Booked")
            ),
        ),
        pid(patient),
        segment(
            "AIS",
            "1",
            None,
            [kind, str(kind).title()],
            ts(appointment.start_time),
            None,
            None,
            str(minutes),
            "min",
        ),
    ]
    if staff is not None:
        segs.append(
            segment(
                "AIP",
                "1",
                None,
                [str(staff.staff_id), *_split_name(staff.full_name)],
                [getattr(staff.staff_type, "value", "staff")],
            )
        )
    return Message(segs)


def ack(
    received: Message | None,
    code: str,
    text: str = "",
    errors: list[dict[str, str]] | None = None,
) -> Message:
    """General acknowledgment (ACK) for a received message."""
    event = received.get("MSH-9-2") if received else ""
    reply_to = Party(
        application=(received.get("MSH-3-1") if received else "") or "UNKNOWN",
        facility=(received.get("MSH-4-1") if received else "") or "",
    )
    segs = [
        msh(f"ACK^{event}" if event else "ACK", "ACK", to=reply_to),
        segment("MSA", code, received.control_id if received else "", text or None),
    ]
    for err in errors or []:
        segs.append(
            segment(
                "ERR",
                None,
                [err.get("location", "")],
                [err.get("code", ""), "", "HL70357"],
                "E" if code != "AR" else "E",
                None,
                None,
                None,
                err.get("message"),
            )
        )
    return Message(segs)


def qbp(
    patient_identifier_value: str, *, tag: str | None = None, to: Party | None = None
) -> Message:
    """QBP^Q21 (IHE PDQ style): ask for one patient's demographics by identifier."""
    return Message(
        [
            msh("QBP^Q21", "QBP_Q21", to=to),
            segment(
                "QPD",
                ["IHE PDQ Query", "IHE PDQ Query", "IHETF"],
                tag or new_control_id()[:12],
                ["@PID.3.1", patient_identifier_value],
            ),
            segment("RCP", "I", ["1", "RD"]),
        ]
    )


def rsp(query: Message, patients: list[Any]) -> Message:
    """RSP^K21 answer to a QBP^Q21: OK with PID segments, or NF (not found)."""
    reply_to = Party(
        application=query.get("MSH-3-1") or "UNKNOWN",
        facility=query.get("MSH-4-1") or "",
    )
    qpd = query.segment("QPD")
    segs = [
        msh("RSP^K21", "RSP_K21", to=reply_to),
        segment("MSA", "AA", query.control_id),
        segment("QAK", query.get("QPD-2"), "OK" if patients else "NF"),
    ]
    if qpd is not None:
        segs.append(qpd)
    for patient in patients:
        segs.append(pid(patient))
    return Message(segs)
