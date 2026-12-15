"""B3.8: one patient's whole journey through the system, end to end.

register -> verify by the emailed link -> sign in -> book a visit -> encounter
and SOAP note -> lab order and result -> SNOMED diagnosis coded to ICD-10 ->
invoice held until coding is confirmed -> payment -> the HL7 trail and the
patient's own view of the record.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app.extensions import db
from app.services.terminology import ensure_demo_release

EMAIL = "journey.patient@hcis.test"
PASSWORD = "Journey@12345"


def mailed_token(client, kind):
    for message in client.get("/api/v1/auth/dev-mailbox").json["messages"]:
        if message["kind"] == kind and message["to"] == EMAIL:
            text = message["text"]
            return text[text.index("?token=") + 7 :].split()[0]
    raise AssertionError(f"no {kind} email")


def test_patient_journey_end_to_end(app, client, tokens, people):
    with app.app_context():
        ensure_demo_release(db.session)
        db.session.commit()
    staff, admin = tokens["staff"], tokens["admin"]

    # 1. Registration and email verification (C9).
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Journey Patient",
            "email": EMAIL,
            "password": PASSWORD,
            "birth_date": "1990-05-01",
            "gender": "male",
            "phone": "01012345678",
        },
    )
    assert registered.status_code == 201, registered.json
    denied = client.post(
        "/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}
    )
    assert denied.status_code == 403
    token = mailed_token(client, "verify_email")
    assert (
        client.post("/api/v1/auth/verify-email", json={"token": token}).status_code
        == 200
    )
    login = client.post(
        "/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}
    )
    assert login.status_code == 200, login.json
    me = {"Authorization": f"Bearer {login.json['access_token']}"}
    patient_id = int(
        client.get("/api/v1/fhir/Patient", headers=me).json["entry"][0]["resource"][
            "id"
        ]
    )

    # 2. The patient books a consultation.
    day = date.today() + timedelta(days=9)
    while day.weekday() >= 4:  # stay on a working day
        day += timedelta(days=1)
    start = datetime.combine(day, time(10, 0), tzinfo=timezone.utc)
    booked = client.post(
        "/api/v1/appointments",
        headers=me,
        json={
            "patient_id": patient_id,
            "staff_id": people[2],
            "type": "consultation",
            "start_time": start.isoformat(),
            "end_time": (start + timedelta(minutes=30)).isoformat(),
        },
    )
    assert booked.status_code == 201, booked.json

    # 3. Visit: outpatient encounter, SOAP note, allergy.
    visit = client.post(
        f"/api/v1/patients/{patient_id}/encounters",
        headers=staff,
        json={"encounter_class": "outpatient", "reason": "Knee pain"},
    )
    assert visit.status_code == 201, visit.json
    note = client.post(
        f"/api/v1/patients/{patient_id}/notes",
        headers=staff,
        json={"subjective": "Knee pain", "assessment": "Suspected OA", "plan": "Labs"},
    )
    assert note.status_code == 201

    # 4. Lab order and a normalised, flagged result.
    order = client.post(
        f"/api/v1/patients/{patient_id}/orders", headers=staff, json={"code": "1988-5"}
    ).json
    client.post(
        f"/api/v1/orders/{order['order_id']}/status",
        headers=staff,
        json={"status": "in_progress"},
    )
    result = client.post(
        f"/api/v1/orders/{order['order_id']}/results",
        headers=staff,
        json={"value": "1.4", "unit": "mg/dL"},
    ).json
    assert result["flag"] == "H" and result["unit"] == "mg/L"

    # 5. Diagnosis coded SNOMED -> ICD-10; billing waits for confirmation.
    diagnosis = client.post(
        f"/api/v1/patients/{patient_id}/diagnoses",
        headers=staff,
        json={"concept_id": "DEMO-A", "context": []},
    ).json
    service = client.get("/api/v1/services", headers=admin).json[0]["service_id"]
    bill = client.post(
        "/api/v1/invoices",
        headers=staff,
        json={
            "patient_id": patient_id,
            "due_date": (date.today() + timedelta(days=30)).isoformat(),
            "diagnosis_id": diagnosis["diagnosis_id"],
            "items": [{"service_id": service, "quantity": 1}],
        },
    ).json
    payment = {"amount": "1.00", "method": "cash"}
    path = f"/api/v1/invoices/{bill['invoice_id']}/payments"
    assert client.post(path, headers=admin, json=payment).status_code == 409
    confirmed = client.put(
        f"/api/v1/diagnoses/{diagnosis['diagnosis_id']}/codes",
        headers=staff,
        json={"selections": [{"group": 1, "code": "TEST-1"}], "confirm": True},
    )
    assert confirmed.status_code == 200, confirmed.json
    assert client.post(path, headers=admin, json=payment).status_code == 201

    # 6. HL7 trail: registration, order and result were all messaged.
    types = {
        m["message_type"]
        for m in client.get(
            "/api/v1/hl7/messages",
            headers=admin,
            query_string={"patient_id": patient_id},
        ).json
    }
    assert {"ADT^A04", "ORM^O01", "ORU^R01"} <= types, types

    # 7. The patient sees their own record, and only their own.
    summary = client.get(f"/api/v1/patients/{patient_id}/summary", headers=me)
    assert summary.status_code == 200
    assert (
        client.get(f"/api/v1/patients/{people[0]}/summary", headers=me).status_code
        == 403
    )
