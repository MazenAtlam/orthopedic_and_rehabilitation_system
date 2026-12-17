"""Phase 6: clinical record, ADT encounters, orders/RIS, results and SNOMED → ICD-10
coding."""

from __future__ import annotations

import csv
import re
from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.hl7 import parse
from app.services.terminology import DEMO_RELEASE, ensure_demo_release
from scripts.make_demo_dicom import build_series

from tests.integration.test_imaging_api import services, upload  # noqa: F401 (fixture)


@pytest.fixture(scope="module", autouse=True)
def demo_terminology(app):
    with app.app_context():
        ensure_demo_release(db.session)
        db.session.commit()


def hl7(client, tokens, kind, patient_id):
    return client.get(
        "/api/v1/hl7/messages",
        headers=tokens["admin"],
        query_string={"type": kind, "patient_id": patient_id},
    ).json


# ---- record


def test_patient_record_summary_consent_and_export(client, tokens, people):
    patient_id = people[0]
    staff, own = tokens["staff"], tokens["patient"]
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/allergies",
            headers=staff,
            json={"substance": "Penicillin", "reaction": "Rash", "severity": "severe"},
        ).status_code
        == 201
    )
    reported = client.post(
        f"/api/v1/patients/{patient_id}/allergies",
        headers=own,
        json={"substance": "Latex", "severity": "mild"},
    ).json
    assert reported["patient_reported"] is True
    problem = client.post(
        f"/api/v1/patients/{patient_id}/problems",
        headers=staff,
        json={"description": "Knee osteoarthritis", "onset_date": "2025-01-10"},
    )
    assert problem.status_code == 201, problem.json
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/problems",
            headers=own,
            json={"description": "x"},
        ).status_code
        == 403
    )
    note = client.post(
        f"/api/v1/patients/{patient_id}/notes",
        headers=staff,
        json={
            "subjective": "Pain on stairs",
            "assessment": "OA flare",
            "plan": "Physio",
        },
    )
    assert note.status_code == 201 and note.json["author_name"] == "Demo Clinician"
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/notes", headers=staff, json={}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/observations",
            headers=own,
            json={"code": "72514-3", "value": 6},
        ).json["source"]
        == "patient-reported"
    )
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/observations",
            headers=own,
            json={"code": "72514-3", "value": 11},
        ).status_code
        == 422
    )

    summary = client.get(f"/api/v1/patients/{patient_id}/summary", headers=own).json
    assert summary["mrn"] == f"MRN{patient_id:07d}"
    assert {a["substance"] for a in summary["allergies"]} >= {"Penicillin", "Latex"}
    assert summary["active_problems"][0]["description"] == "Knee osteoarthritis"

    # 8.3 consent controls the 3.4 de-identified export.
    export = client.get("/api/v1/research/export.csv", headers=tokens["admin"])
    assert "Penicillin" not in export.get_data(as_text=True)
    assert "observation" not in export.get_data(as_text=True)
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/consents",
            headers=own,
            json={"scope": "research", "granted": True},
        ).status_code
        == 201
    )
    data = client.get("/api/v1/research/export.csv", headers=tokens["admin"]).get_data(
        as_text=True
    )
    rows = list(csv.DictReader(data.splitlines()))
    assert any(row["code"] == "72514-3" for row in rows)
    assert "Nour" not in data and "patient_id" not in rows[0]
    for row in rows:
        assert re.fullmatch(r"[0-9a-f]{16}", row["pseudonym"])
        assert row["pseudonym"] != str(patient_id)
    client.post(
        f"/api/v1/patients/{patient_id}/consents",
        headers=own,
        json={"scope": "research", "granted": False},
    )
    assert "72514-3" not in client.get(
        "/api/v1/research/export.csv", headers=tokens["admin"]
    ).get_data(as_text=True)
    assert client.get("/api/v1/research/export.csv", headers=staff).status_code == 403


def test_duplicate_detection_flags_similar_patients(client, tokens):
    pairs = client.get("/api/v1/patients/duplicates", headers=tokens["staff"]).json
    assert isinstance(pairs, list)
    assert (
        client.get("/api/v1/patients/duplicates", headers=tokens["patient"]).status_code
        == 403
    )


def test_inpatient_admit_transfer_discharge_sends_adt(client, tokens, people):
    patient_id = people[1]
    staff = tokens["staff"]
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/encounters",
            headers=staff,
            json={"encounter_class": "inpatient"},
        ).status_code
        == 422
    )
    stay = client.post(
        f"/api/v1/patients/{patient_id}/encounters",
        headers=staff,
        json={
            "encounter_class": "inpatient",
            "location": "ORTHO-WARD-1^BED-3",
            "reason": "ORIF",
        },
    )
    assert stay.status_code == 201, stay.json
    encounter_id = stay.json["encounter_id"]
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/encounters",
            headers=staff,
            json={"encounter_class": "inpatient", "location": "X"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/encounters/{encounter_id}/transfer",
            headers=staff,
            json={"location": "REHAB-WARD-2"},
        ).status_code
        == 200
    )
    closed = client.post(
        f"/api/v1/encounters/{encounter_id}/close",
        headers=staff,
        json={"disposition": "home"},
    )
    assert closed.status_code == 200 and closed.json["status"] == "finished"
    assert (
        client.post(
            f"/api/v1/encounters/{encounter_id}/close", headers=staff, json={}
        ).status_code
        == 409
    )
    events = client.get(
        f"/api/v1/patients/{patient_id}/encounters", headers=staff
    ).json[0]["events"]
    assert [e["event_type"] for e in events] == ["admit", "transfer", "discharge"]
    for kind, location in (
        ("ADT^A01", "ORTHO-WARD-1^BED-3"),
        ("ADT^A02", "REHAB-WARD-2"),
        ("ADT^A03", "REHAB-WARD-2"),
    ):
        message = client.get(
            "/api/v1/hl7/messages/"
            f"{hl7(client, tokens, kind, patient_id)[0]['message_id']}",
            headers=tokens["admin"],
        ).json
        parsed = parse(message["raw"])
        assert parsed.get("PV1-2") == "I"
        assert parsed.get("PV1-3-1") == location
        assert parsed.get("PV1-19-1") == f"ENC{encounter_id}"
    discharge = parse(
        client.get(
            "/api/v1/hl7/messages/"
            f"{hl7(client, tokens, 'ADT^A03', patient_id)[0]['message_id']}",
            headers=tokens["admin"],
        ).json["raw"]
    )
    assert discharge.get("PV1-45")


# ---- RIS


def test_imaging_order_full_ris_workflow(
    client, tokens, people, services  # noqa: F811
):  # noqa: F811
    patient_id = people[0]
    doctor, radiologist = tokens["staff"], tokens["radiologist"]
    created = client.post(
        f"/api/v1/patients/{patient_id}/orders",
        headers=doctor,
        json={
            "code": "24816-1",
            "priority": "urgent",
            "indication": "Suspected tibial plateau fracture",
        },
    )
    assert created.status_code == 201, created.json
    order = created.json
    assert (
        order["accession_number"].startswith("ACC") and order["status"] == "requested"
    )
    assert order["modality"] == "CT" and order["duration_minutes"] == 30
    orm = parse(
        client.get(
            "/api/v1/hl7/messages/"
            f"{hl7(client, tokens, 'ORM^O01', patient_id)[0]['message_id']}",
            headers=tokens["admin"],
        ).json["raw"]
    )
    assert orm.get("ORC-1") == "NW" and orm.get("OBR-18") == order["accession_number"]
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/orders",
            headers=radiologist,
            json={"code": "24816-1"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/orders",
            headers=doctor,
            json={"code": "NOPE"},
        ).status_code
        == 422
    )

    oid = order["order_id"]
    path = f"/api/v1/orders/{oid}/status"
    assert (
        client.post(path, headers=doctor, json={"status": "in_progress"}).status_code
        == 409
    )
    rads = client.get("/api/v1/staff/radiologists", headers=doctor).json
    when = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    scheduled = client.post(
        path,
        headers=doctor,
        json={
            "status": "scheduled",
            "scheduled_at": when,
            "device": "CT-1",
            "radiologist_id": rads[0]["staff_id"],
        },
    )
    assert scheduled.status_code == 200, scheduled.json
    assert (
        client.post(path, headers=doctor, json={"status": "arrived"}).status_code == 200
    )
    started = client.post(
        path, headers=radiologist, json={"status": "in_progress"}
    ).json
    assert started["technologist_name"] == "Demo Radiologist"
    worklist = client.get(
        "/api/v1/orders",
        headers=radiologist,
        query_string={"category": "imaging", "mine": "1"},
    ).json
    assert any(w["order_id"] == oid for w in worklist)

    # Modality → PACS with the accession number: the broker completes the order.
    uploaded = upload(client, doctor, patient_id, build_series(2, 16))
    assert uploaded.status_code in (200, 201)
    files = build_series(3, 16)
    from io import BytesIO

    import pydicom

    stamped = []
    for raw in files:
        ds = pydicom.dcmread(BytesIO(raw))
        ds.AccessionNumber = order["accession_number"]
        buf = BytesIO()
        ds.save_as(buf)
        stamped.append(buf.getvalue())
    linked = upload(client, doctor, patient_id, stamped)
    assert linked.status_code == 201, linked.json
    assert linked.json["order_id"] == oid
    detail = client.get(f"/api/v1/orders/{oid}", headers=doctor).json
    assert (
        detail["status"] == "completed" and detail["scan_id"] == linked.json["scan_id"]
    )

    report = {
        "technique": "Axial CT, 1 mm",
        "findings": "Depressed lateral tibial plateau fracture.",
        "impression": "Schatzker II fracture.",
    }
    draft = client.put(f"/api/v1/orders/{oid}/report", headers=radiologist, json=report)
    assert draft.status_code == 200 and draft.json["report"]["status"] == "preliminary"
    assert (
        client.get(f"/api/v1/orders/{oid}", headers=tokens["patient"]).json["report"]
        is None
    )  # patients see final reports only
    assert (
        client.put(
            f"/api/v1/orders/{oid}/report", headers=doctor, json=report | {"sign": True}
        ).status_code
        == 403
    )
    signed = client.put(
        f"/api/v1/orders/{oid}/report",
        headers=radiologist,
        json=report | {"sign": True},
    ).json
    assert signed["status"] == "reported" and signed["report"]["status"] == "final"
    assert signed["report"]["indication"] == "Suspected tibial plateau fracture"
    assert [h["to_status"] for h in signed["history"]] == [
        "requested",
        "scheduled",
        "arrived",
        "in_progress",
        "completed",
        "reported",
    ]
    assert (
        client.get(f"/api/v1/orders/{oid}", headers=tokens["patient"]).json["report"][
            "impression"
        ]
        == "Schatzker II fracture."
    )
    oru = parse(
        client.get(
            "/api/v1/hl7/messages/"
            f"{hl7(client, tokens, 'ORU^R01', patient_id)[0]['message_id']}",
            headers=tokens["admin"],
        ).json["raw"]
    )
    assert oru.get("OBR-25") == "F" and oru.get("OBR-18") == order["accession_number"]
    assert "Schatzker II" in oru.get("OBX[4]-5")

    dashboard = client.get("/api/v1/ris/dashboard", headers=tokens["admin"]).json
    assert (
        dashboard["by_status"]["reported"] >= 1
        and dashboard["revenue_by_device"]["CT-1"] >= 1800
    )
    assert dashboard["mean_turnaround_hours"] is not None


def test_report_signed_on_first_save_is_final(client, tokens, people):
    """Writing and signing in one step gives a final report (HL7 F), not amended."""
    doctor, radiologist = tokens["staff"], tokens["radiologist"]
    order = client.post(
        f"/api/v1/patients/{people[0]}/orders",
        headers=doctor,
        json={"code": "36554-4", "indication": "Knee pain"},
    ).json
    path = f"/api/v1/orders/{order['order_id']}/status"
    when = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    assert (
        client.post(
            path, headers=doctor, json={"status": "scheduled", "scheduled_at": when}
        ).status_code
        == 200
    )
    for status in ("arrived", "in_progress", "completed"):
        assert (
            client.post(path, headers=radiologist, json={"status": status}).status_code
            == 200
        )
    signed = client.put(
        f"/api/v1/orders/{order['order_id']}/report",
        headers=radiologist,
        json={
            "findings": "Joint space narrowing.",
            "impression": "Knee OA.",
            "sign": True,
        },
    ).json
    assert signed["status"] == "reported" and signed["report"]["status"] == "final"


def test_lab_order_result_normalisation_and_cancel(client, tokens, people):
    patient_id = people[1]
    doctor = tokens["staff"]
    lab = client.post(
        f"/api/v1/patients/{patient_id}/orders", headers=doctor, json={"code": "1988-5"}
    ).json
    assert lab["accession_number"] is None
    oid = lab["order_id"]
    assert (
        client.post(
            f"/api/v1/orders/{oid}/results", headers=doctor, json={"value": 3}
        ).status_code
        == 409
    )
    client.post(
        f"/api/v1/orders/{oid}/status", headers=doctor, json={"status": "in_progress"}
    )
    result = client.post(
        f"/api/v1/orders/{oid}/results",
        headers=doctor,
        json={"value": "1.4", "unit": "mg/dL", "source": "Analyzer-7"},
    ).json
    assert (
        result["value_numeric"] == 14.0 and result["unit"] == "mg/L"
    )  # 3.21 converted
    assert (
        result["original_value"] == "1.4"
        and result["original_unit"] == "mg/dL"
        and result["flag"] == "H"
    )
    assert result["source"] == "Analyzer-7"
    assert (
        client.post(
            f"/api/v1/orders/{oid}/results",
            headers=doctor,
            json={"value": 1, "unit": "furlong"},
        ).status_code
        == 422
    )
    assert (
        client.get(f"/api/v1/orders/{oid}", headers=doctor).json["status"] == "reported"
    )
    oru = parse(
        client.get(
            "/api/v1/hl7/messages/"
            f"{hl7(client, tokens, 'ORU^R01', patient_id)[0]['message_id']}",
            headers=tokens["admin"],
        ).json["raw"]
    )
    assert (
        oru.get("OBX-2") == "NM"
        and oru.get("OBX-5") == "14.00"
        and oru.get("OBX-8") == "H"
    )

    other = client.post(
        f"/api/v1/patients/{patient_id}/orders",
        headers=doctor,
        json={"code": "36554-4"},
    ).json
    assert (
        client.post(
            f"/api/v1/orders/{other['order_id']}/status",
            headers=doctor,
            json={"status": "cancelled"},
        ).status_code
        == 422
    )
    cancelled = client.post(
        f"/api/v1/orders/{other['order_id']}/status",
        headers=doctor,
        json={"status": "cancelled", "reason": "Patient declined"},
    ).json
    assert cancelled["status"] == "cancelled"
    assert (
        parse(
            client.get(
                "/api/v1/hl7/messages/"
                f"{hl7(client, tokens, 'ORM^O01', patient_id)[0]['message_id']}",
                headers=tokens["admin"],
            ).json["raw"]
        ).get("ORC-1")
        == "CA"
    )


# ---- SNOMED → ICD-10 (appendix cases) ----


def invoice(client, tokens, patient_id, diagnosis_id):
    service = client.get("/api/v1/services", headers=tokens["admin"]).json[0][
        "service_id"
    ]
    resp = client.post(
        "/api/v1/invoices",
        headers=tokens["staff"],
        json={
            "patient_id": patient_id,
            "due_date": "2027-01-31",
            "diagnosis_id": diagnosis_id,
            "items": [{"service_id": service, "quantity": 1}],
        },
    )
    assert resp.status_code == 201, resp.json
    return resp.json


def pay(client, tokens, invoice_id):
    return client.post(
        f"/api/v1/invoices/{invoice_id}/payments",
        headers=tokens["admin"],
        json={"amount": "1.00", "method": "cash"},
    )


def diagnose(client, tokens, patient_id, concept, context=()):
    resp = client.post(
        f"/api/v1/patients/{patient_id}/diagnoses",
        headers=tokens["staff"],
        json={"concept_id": concept, "context": list(context)},
    )
    assert resp.status_code == 201, resp.json
    return resp.json


def codes(client, tokens, diagnosis_id, selections, confirm):
    return client.put(
        f"/api/v1/diagnoses/{diagnosis_id}/codes",
        headers=tokens["staff"],
        json={"selections": selections, "confirm": confirm},
    )


def test_search_is_local_and_marks_the_release_fictional(client, tokens):
    found = client.get(
        "/api/v1/terminology/search",
        headers=tokens["staff"],
        query_string={"q": "DEMO-A"},
    ).json
    assert found["release"]["fictional"] is True
    assert found["items"][0]["concept_id"] == "DEMO-A"
    assert (
        client.get(
            "/api/v1/terminology/search",
            headers=tokens["patient"],
            query_string={"q": "DEMO"},
        ).status_code
        == 403
    )


def test_case_single_match(client, tokens, people):
    d = diagnose(client, tokens, people[1], "DEMO-A")
    assert (
        d["coding_status"] == "proposed" and d["codes"] == []
    )  # nothing assigned before confirmation
    assert d["suggestions"][0]["target"] == "TEST-1"
    bill = invoice(client, tokens, people[1], d["diagnosis_id"])
    assert bill["billing_hold"] is True
    assert (
        pay(client, tokens, bill["invoice_id"]).json["error"]["code"] == "billing_hold"
    )
    confirmed = codes(
        client, tokens, d["diagnosis_id"], [{"group": 1, "code": "TEST-1"}], True
    ).json
    assert (
        confirmed["coding_status"] == "confirmed"
        and confirmed["confirmed_by"] is not None
    )
    after = client.get(
        f"/api/v1/invoices/{bill['invoice_id']}", headers=tokens["admin"]
    ).json
    assert after["billing_hold"] is False and after["icd10_code"] == "TEST-1"
    assert pay(client, tokens, bill["invoice_id"]).status_code == 201


def test_case_alternatives_need_context(client, tokens, people):
    unknown = diagnose(client, tokens, people[0], "DEMO-B")
    assert unknown["coding_status"] == "pending_coding"
    group = unknown["suggestions"][0]
    assert group["target"] is None and group["needs_information"] is True
    assert set(group["alternatives"]) == {"TEST-2", "TEST-3"}
    assert "CONTEXT" in group["advice"]
    assert (
        codes(client, tokens, unknown["diagnosis_id"], [], True).json["error"]["code"]
        == "incomplete_coding"
    )
    x1 = diagnose(client, tokens, people[0], "DEMO-B", ["DEMO-X1"])
    assert x1["suggestions"][0]["target"] == "TEST-2"
    x2 = diagnose(client, tokens, people[0], "DEMO-B", ["DEMO-X2"])
    assert x2["suggestions"][0]["target"] == "TEST-3"


def test_case_two_required_groups(client, tokens, people):
    d = diagnose(client, tokens, people[1], "DEMO-C")
    assert [g["target"] for g in d["suggestions"]] == ["TEST-4", "TEST-5"]
    bill = invoice(client, tokens, people[1], d["diagnosis_id"])
    first = codes(
        client, tokens, d["diagnosis_id"], [{"group": 1, "code": "TEST-4"}], True
    )
    assert first.status_code == 409  # one of two required codes: still on hold
    assert (
        client.get(
            f"/api/v1/invoices/{bill['invoice_id']}", headers=tokens["admin"]
        ).json["billing_hold"]
        is True
    )
    done = codes(
        client,
        tokens,
        d["diagnosis_id"],
        [{"group": 1, "code": "TEST-4"}, {"group": 2, "code": "TEST-5"}],
        True,
    ).json
    assert done["coding_status"] == "confirmed"
    assert [c["icd10_code"] for c in done["codes"]] == ["TEST-4", "TEST-5"]
    detail = client.get(
        f"/api/v1/invoices/{bill['invoice_id']}", headers=tokens["admin"]
    ).json
    assert (
        detail["billing_hold"] is False and len(detail["items"]) == 1
    )  # one charge, not one per code


def test_case_no_match_goes_to_pending_review(client, tokens, people):
    stay = client.post(
        f"/api/v1/patients/{people[1]}/encounters",
        headers=tokens["staff"],
        json={"encounter_class": "outpatient"},
    ).json
    d = client.post(
        f"/api/v1/patients/{people[1]}/diagnoses",
        headers=tokens["staff"],
        json={"concept_id": "DEMO-D", "encounter_id": stay["encounter_id"]},
    ).json
    assert d["coding_status"] == "pending_coding" and d["suggestions"] == []
    held = invoice(client, tokens, people[1], d["diagnosis_id"])
    unrelated = invoice(client, tokens, people[1], None)
    closed = client.post(
        f"/api/v1/encounters/{stay['encounter_id']}/close",
        headers=tokens["staff"],
        json={},
    ).json
    assert closed["pending_coding"] == 1
    review = client.get("/api/v1/diagnoses/pending", headers=tokens["staff"]).json
    assert any(
        r["diagnosis_id"] == d["diagnosis_id"]
        and r["term"].startswith("Fictional disorder D")
        for r in review
    )
    assert (
        pay(client, tokens, unrelated["invoice_id"]).status_code == 201
    )  # only the linked charge is held
    assert pay(client, tokens, held["invoice_id"]).status_code == 409
    assert (
        client.put(
            f"/api/v1/diagnoses/{d['diagnosis_id']}/codes",
            headers=tokens["patient"],
            json={"selections": [], "confirm": True},
        ).status_code
        == 403
    )
    done = codes(
        client, tokens, d["diagnosis_id"], [{"group": 1, "code": "TEST-6"}], True
    ).json
    assert done["coding_status"] == "confirmed"
    assert all(
        r["diagnosis_id"] != d["diagnosis_id"]
        for r in client.get("/api/v1/diagnoses/pending", headers=tokens["staff"]).json
    )
    assert pay(client, tokens, held["invoice_id"]).status_code == 201


def test_release_import_validation_and_activation_keep_old_confirmations(
    client, tokens, people
):
    bad = dict(
        DEMO_RELEASE,
        version="broken",
        rules=[
            {
                "concept": "DEMO-Z",
                "group": 1,
                "priority": 1,
                "rule": "TRUE",
                "target": "TEST-1",
            }
        ],
    )
    rejected = client.post(
        "/api/v1/terminology/releases", headers=tokens["admin"], json=bad
    )
    assert (
        rejected.status_code == 422
        and "unknown concept" in rejected.json["error"]["message"]
    )
    status_before = client.get(
        "/api/v1/terminology/status", headers=tokens["staff"]
    ).json["active"]
    assert (
        status_before["version"] == DEMO_RELEASE["version"]
    )  # a broken import changes nothing

    d = diagnose(client, tokens, people[0], "DEMO-A")
    codes(client, tokens, d["diagnosis_id"], [{"group": 1, "code": "TEST-1"}], True)
    new = dict(DEMO_RELEASE, version="2027-01-demo")
    created = client.post(
        "/api/v1/terminology/releases", headers=tokens["admin"], json=new
    )
    assert created.status_code == 201 and created.json["status"] == "draft"
    assert (
        client.post(
            "/api/v1/terminology/releases", headers=tokens["staff"], json=new
        ).status_code
        == 403
    )
    activated = client.post(
        f"/api/v1/terminology/releases/{created.json['release_id']}/activate",
        headers=tokens["admin"],
    ).json
    assert activated["status"] == "active"
    releases = client.get("/api/v1/terminology/releases", headers=tokens["staff"]).json
    assert sum(r["status"] == "active" for r in releases) == 1
    kept = [
        x
        for x in client.get(
            f"/api/v1/patients/{people[0]}/diagnoses", headers=tokens["staff"]
        ).json
        if x["diagnosis_id"] == d["diagnosis_id"]
    ][0]
    assert (
        kept["coding_status"] == "confirmed"
        and kept["codes"][0]["icd10_code"] == "TEST-1"
    )
    # restore the demo release for other tests
    original = [r for r in releases if r["version"] == DEMO_RELEASE["version"]][0]
    client.post(
        f"/api/v1/terminology/releases/{original['release_id']}/activate",
        headers=tokens["admin"],
    )


# ---- care extras


def test_access_log_is_admin_only_and_filters(client, tokens, people):
    client.get(f"/api/v1/patients/{people[0]}/summary", headers=tokens["staff"])
    log = client.get(
        "/api/v1/audit", headers=tokens["admin"], query_string={"action": "allergy"}
    ).json
    assert log["total"] >= 1 and all(
        i["action"].startswith("allergy") for i in log["items"]
    )
    assert {"email", "resource", "created_at"} <= set(log["items"][0])
    assert client.get("/api/v1/audit", headers=tokens["staff"]).status_code == 403
    assert (
        client.get(
            "/api/v1/audit", headers=tokens["admin"], query_string={"from": "nope"}
        ).status_code
        == 422
    )


def test_reminders_follow_the_record(client, tokens, people):
    patient_id = people[1]
    for value in (3, 5, 8):
        client.post(
            f"/api/v1/patients/{patient_id}/observations",
            headers=tokens["staff"],
            json={"code": "72514-3", "value": value},
        )
    client.post(
        f"/api/v1/patients/{patient_id}/allergies",
        headers=tokens["staff"],
        json={"substance": "Iodinated contrast", "severity": "severe"},
    )
    diagnose(client, tokens, patient_id, "DEMO-B")  # unconfirmed: a coding reminder
    staff_view = client.get(
        f"/api/v1/patients/{patient_id}/reminders", headers=tokens["staff"]
    ).json
    kinds = {r["kind"] for r in staff_view}
    assert {"pain", "allergy", "result", "coding"} <= kinds
    assert any("8/10" in r["message"] for r in staff_view)
    patient_view = client.get(
        f"/api/v1/patients/{patient_id}/reminders", headers=tokens["other"]
    ).json
    assert "coding" not in {r["kind"] for r in patient_view}
    assert (
        client.get(
            f"/api/v1/patients/{patient_id}/reminders", headers=tokens["patient"]
        ).status_code
        == 403
    )


def test_insurance_coverage_splits_the_invoice(client, tokens, people):
    patient_id = people[1]
    bad = client.post(
        f"/api/v1/patients/{patient_id}/coverages",
        headers=tokens["staff"],
        json={"payer_name": "X", "member_id": "1", "coverage_percent": 120},
    )
    assert bad.status_code == 422
    coverage = client.post(
        f"/api/v1/patients/{patient_id}/coverages",
        headers=tokens["staff"],
        json={
            "payer_name": "Demo Health Insurance (fictional)",
            "member_id": "DHI-0042",
            "plan_name": "Gold",
            "coverage_percent": 80,
            "valid_from": "2026-01-01",
        },
    )
    assert coverage.status_code == 201, coverage.json
    cid = coverage.json["coverage_id"]
    assert (
        client.post(
            f"/api/v1/patients/{patient_id}/coverages",
            headers=tokens["patient"],
            json={},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/patients/{patient_id}/coverages", headers=tokens["other"]
        ).json[0]["member_id"]
        == "DHI-0042"
    )
    service = client.get("/api/v1/services", headers=tokens["admin"]).json[0]
    other_patient = client.post(
        "/api/v1/invoices",
        headers=tokens["staff"],
        json={
            "patient_id": people[0],
            "due_date": "2027-01-31",
            "coverage_id": cid,
            "items": [{"service_id": service["service_id"], "quantity": 1}],
        },
    )
    assert other_patient.status_code == 422
    bill = client.post(
        "/api/v1/invoices",
        headers=tokens["staff"],
        json={
            "patient_id": patient_id,
            "due_date": "2027-01-31",
            "coverage_id": cid,
            "items": [{"service_id": service["service_id"], "quantity": 2}],
        },
    ).json
    total = float(bill["total_amount"])
    assert bill["coverage"]["payer_name"].startswith("Demo Health")
    assert float(bill["coverage"]["insurer_share"]) == pytest.approx(total * 0.8)
    assert float(bill["coverage"]["patient_share"]) == pytest.approx(total * 0.2)
    client.patch(
        f"/api/v1/coverages/{cid}", headers=tokens["staff"], json={"active": False}
    )
    again = client.post(
        "/api/v1/invoices",
        headers=tokens["staff"],
        json={
            "patient_id": patient_id,
            "due_date": "2027-01-31",
            "coverage_id": cid,
            "items": [{"service_id": service["service_id"], "quantity": 1}],
        },
    )
    assert again.status_code == 422


BUNDLE = {
    "resourceType": "Bundle",
    "type": "collection",
    "meta": {"source": "urn:demo:cairo-general-ehr"},
    "entry": [
        {"resource": {"resourceType": "Patient", "birthDate": "1993-03-12"}},
        {
            "resource": {
                "resourceType": "AllergyIntolerance",
                "code": {"text": "Ibuprofen"},
                "criticality": "high",
                "reaction": [{"manifestation": [{"text": "Bronchospasm"}]}],
            }
        },
        {
            "resource": {
                "resourceType": "Condition",
                "code": {
                    "coding": [
                        {
                            "system": "http://snomed.info/sct",
                            "display": "Old ankle fracture",
                        }
                    ]
                },
                "clinicalStatus": {
                    "coding": [
                        {
                            "system": (
                                "http://terminology.hl7.org/"
                                "CodeSystem/condition-clinical"
                            ),
                            "code": "resolved",
                        }
                    ]
                },
                "onsetDateTime": "2019-06-01",
            }
        },
        {
            "resource": {
                "resourceType": "Observation",
                "status": "final",
                "code": {
                    "coding": [
                        {
                            "system": "http://loinc.org",
                            "code": "718-7",
                            "display": "Hemoglobin",
                        }
                    ]
                },
                "valueQuantity": {"value": 10.9, "unit": "g/dL"},
                "referenceRange": [{"low": {"value": 12}, "high": {"value": 17.5}}],
                "effectiveDateTime": "2026-11-30T08:00:00Z",
            }
        },
        {"resource": {"resourceType": "MedicationStatement"}},
    ],
}


def test_fhir_bundle_import_keeps_the_source(client, tokens, people):
    patient_id = people[0]
    url = f"/api/v1/patients/{patient_id}/import/fhir-bundle"
    wrong = dict(
        BUNDLE,
        entry=[{"resource": {"resourceType": "Patient", "birthDate": "1970-01-01"}}]
        + BUNDLE["entry"][1:],
    )
    assert (
        client.post(url, headers=tokens["staff"], json=wrong).json["error"]["code"]
        == "identity_mismatch"
    )
    assert client.post(url, headers=tokens["patient"], json=BUNDLE).status_code == 403
    done = client.post(url, headers=tokens["staff"], json=BUNDLE)
    assert done.status_code == 201, done.json
    assert done.json["imported"] == {
        "AllergyIntolerance": 1,
        "Condition": 1,
        "Observation": 1,
    }
    assert done.json["skipped"] == ["MedicationStatement is not imported"]
    allergy = [
        a
        for a in client.get(
            f"/api/v1/patients/{patient_id}/allergies", headers=tokens["staff"]
        ).json
        if a["substance"] == "Ibuprofen"
    ][0]
    assert (
        allergy["severity"] == "severe"
        and allergy["source"] == "FHIR:urn:demo:cairo-general-ehr"
    )
    problem = [
        p
        for p in client.get(
            f"/api/v1/patients/{patient_id}/problems", headers=tokens["staff"]
        ).json
        if p["description"] == "Old ankle fracture"
    ][0]
    assert problem["status"] == "resolved" and problem["onset_date"] == "2019-06-01"
    hb = client.get(
        f"/api/v1/patients/{patient_id}/observations",
        headers=tokens["staff"],
        query_string={"code": "718-7"},
    ).json[0]
    assert hb["flag"] == "L" and hb["observed_at"].startswith("2026-11-30")
