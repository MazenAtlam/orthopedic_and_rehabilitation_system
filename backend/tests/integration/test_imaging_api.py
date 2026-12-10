"""Phase 3 imaging API: upload, access control, viewer gateway, CDSS review, notes."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import pytest
from pydicom.uid import generate_uid

import app.api.v1.cdss as cdss_routes
from app.services.pacs import inspect_dicom
from scripts.make_demo_dicom import build_series


class FakePacs:
    def __init__(self) -> None:
        self.studies: dict[str, list[bytes]] = {}

    def store_instance(self, payload: bytes) -> str:
        study_id = inspect_dicom(payload).study_uid.replace(".", "")[-20:]
        self.studies.setdefault(study_id, []).append(payload)
        return study_id

    def study_instance_ids(self, orthanc_study_id: str) -> list[str]:
        return [
            f"{orthanc_study_id}-{i}"
            for i in range(len(self.studies.get(orthanc_study_id, [])))
        ]

    def instance_file(self, instance_id: str) -> bytes:
        study, index = instance_id.rsplit("-", 1)
        return self.studies[study][int(index)]


class FakeCdss:
    """Stands in for app.services.cdss_client.analyze_study (plan C1)."""

    def __init__(self) -> None:
        self.calls: list[tuple[int, str]] = []

    def __call__(self, scan_id: int, orthanc_id: str) -> dict[str, Any]:
        self.calls.append((scan_id, orthanc_id))
        box = {"label": "fracture", "confidence": 0.87}
        return {
            "scan_id": scan_id,
            "model_version": "ortho-det-v1.0",
            "finding": "Possible fracture (1 region)",
            "confidence": 0.87,
            "detections": [{**box, "x": 0.41, "y": 0.52, "w": 0.12, "h": 0.09}],
            "image_width": 16,
            "image_height": 16,
            "report_text": "AI-assisted result, requires clinician review. "
            "Possible fracture in 1 region.",
        }


@pytest.fixture
def services(app, monkeypatch):
    pacs, cdss = FakePacs(), FakeCdss()
    app.extensions["pacs_client"] = pacs
    monkeypatch.setattr(cdss_routes, "analyze_study", cdss)
    yield pacs, cdss
    app.extensions.pop("pacs_client", None)


def upload(client, headers, patient_id, files, **form):
    data = {"patient_id": str(patient_id), **form}
    data["file"] = [(BytesIO(blob), f"slice{i}.dcm") for i, blob in enumerate(files)]
    return client.post(
        "/api/v1/scans",
        headers=headers,
        data=data,
        content_type="multipart/form-data",
    )


def test_upload_list_and_role_access(client, tokens, people, services):
    patient, other, _ = people
    pacs, _cdss = services
    series = build_series(6, 32)

    for role in ("patient", "admin"):
        assert upload(client, tokens[role], patient, series).status_code == 403

    response = upload(client, tokens["staff"], patient, series)
    assert response.status_code == 201, response.json
    scan = response.json
    assert scan["modality"] == "CT" and scan["body_part"] == "KNEE"
    assert scan["instances_uploaded"] == 6
    assert sum(len(v) for v in pacs.studies.values()) == 6

    # Same study again appends instead of creating a second record.
    again = upload(client, tokens["staff"], patient, series[:2])
    assert again.status_code == 200 and again.json["scan_id"] == scan["scan_id"]

    # The study cannot be attached to a different patient.
    assert upload(client, tokens["staff"], other, series[:1]).status_code == 409

    staff_list = client.get(
        f"/api/v1/scans?patient_id={patient}", headers=tokens["staff"]
    )
    assert any(s["scan_id"] == scan["scan_id"] for s in staff_list.json)
    own = client.get(f"/api/v1/scans?patient_id={patient}", headers=tokens["patient"])
    assert own.status_code == 200
    assert all("orthanc_id" not in s for s in own.json)
    assert (
        client.get(f"/api/v1/scans?patient_id={patient}", headers=tokens["other"])
    ).status_code == 403
    assert (
        client.get(f"/api/v1/scans?patient_id={patient}", headers=tokens["admin"])
    ).status_code == 403


def test_upload_rejects_bad_files(client, tokens, people, services):
    patient = people[0]
    bad = upload(client, tokens["staff"], patient, [b"not a dicom file"])
    assert bad.status_code == 422 and bad.json["error"]["code"] == "invalid_dicom"
    mixed = upload(
        client,
        tokens["staff"],
        patient,
        build_series(1, 16) + build_series(1, 16),
    )
    assert mixed.status_code == 422
    empty = client.post(
        "/api/v1/scans",
        headers=tokens["staff"],
        data={"patient_id": str(patient)},
        content_type="multipart/form-data",
    )
    assert empty.status_code == 422


def test_viewer_token_cookie_gates_dicomweb(client, tokens, people, services):
    patient = people[0]
    study_uid = generate_uid()
    scan = upload(
        client, tokens["staff"], patient, build_series(3, 16, study_uid=study_uid)
    ).json

    assert (
        client.get(
            f"/api/v1/scans/{scan['scan_id']}/viewer-token", headers=tokens["other"]
        ).status_code
        == 403
    )

    gateway = "/api/v1/viewer/authorize"
    allowed_uri = f"/dicom-web/studies/{study_uid}/series"
    viewer = client.application.test_client()
    assert (
        viewer.get(gateway, headers={"X-Original-URI": allowed_uri}).status_code == 403
    )

    response = viewer.get(
        f"/api/v1/scans/{scan['scan_id']}/viewer-token", headers=tokens["patient"]
    )
    assert response.status_code == 200
    assert response.json["ohif_url"].endswith(f"StudyInstanceUIDs={study_uid}")
    cookie = response.headers["Set-Cookie"]
    assert f"vt_{scan['scan_id']}=" in cookie and "HttpOnly" in cookie

    def check(uri: str) -> int:
        return viewer.get(gateway, headers={"X-Original-URI": uri}).status_code

    assert check(allowed_uri) == 204
    assert check(f"/dicom-web/studies?StudyInstanceUID={study_uid}") == 204
    assert check("/ohif/viewer") == 204
    assert check(f"/dicom-web/studies/{generate_uid()}/series") == 403
    assert check("/dicom-web/studies?PatientID=DEMO-0001") == 403
    assert check("/patients") == 403

    # The viewer token is not an API access token.
    token = response.json["viewer_token"]
    assert (
        client.get(
            "/api/v1/profile", headers={"Authorization": f"Bearer {token}"}
        ).status_code
        == 401
    )


def test_cdss_analysis_review_and_patient_visibility(client, tokens, people, services):
    patient = people[0]
    _pacs, cdss = services
    # D12: the CDSS analyzes single-image studies only.
    scan = upload(client, tokens["staff"], patient, build_series(1, 16)).json
    scan_id = scan["scan_id"]

    assert (
        client.get(
            f"/api/v1/scans/{scan_id}/cdss-result", headers=tokens["staff"]
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/scans/{scan_id}/analyze", headers=tokens["patient"]
        ).status_code
        == 403
    )
    result = client.post(f"/api/v1/scans/{scan_id}/analyze", headers=tokens["staff"])
    assert result.status_code == 201, result.json
    assert result.json["review_status"] == "pending"
    # Only identifiers go to the CDSS service; it fetches an anonymized copy.
    assert cdss.calls == [(scan_id, scan["orthanc_id"])]
    assert len(result.json["detections"]) == 1
    assert result.json["overlay_url"].endswith(f"/{result.json['result_id']}/overlay")

    staff_view = client.get(
        f"/api/v1/scans/{scan_id}/cdss-result", headers=tokens["staff"]
    )
    assert staff_view.json["finding"] == "Possible fracture (1 region)"
    assert (
        client.get(
            f"/api/v1/scans/{scan_id}/cdss-result", headers=tokens["patient"]
        ).status_code
        == 404
    )

    result_id = result.json["result_id"]
    reviewed = client.patch(
        f"/api/v1/cdss-results/{result_id}/review",
        headers=tokens["staff"],
        json={"review_status": "accepted"},
    )
    assert reviewed.status_code == 200 and reviewed.json["review_status"] == "accepted"
    assert (
        client.patch(
            f"/api/v1/cdss-results/{result_id}/review",
            headers=tokens["staff"],
            json={"review_status": "rejected"},
        ).status_code
        == 409
    )
    patient_view = client.get(
        f"/api/v1/scans/{scan_id}/cdss-result", headers=tokens["patient"]
    )
    assert patient_view.status_code == 200
    assert patient_view.json["review_status"] == "accepted"


def test_annotations_saved_by_staff_read_by_owner(client, tokens, people, services):
    patient = people[0]
    scan_id = upload(client, tokens["staff"], patient, build_series(2, 16)).json[
        "scan_id"
    ]
    path = f"/api/v1/scans/{scan_id}/annotations"
    payload = {
        "type": "length",
        "data": {"value": 12.5, "unit": "mm"},
        "note": "Patellar tendon",
    }
    assert client.post(path, headers=tokens["patient"], json=payload).status_code == 403
    created = client.post(path, headers=tokens["staff"], json=payload)
    assert created.status_code == 201, created.json
    listed = client.get(path, headers=tokens["patient"])
    assert listed.status_code == 200
    assert listed.json[-1]["note"] == "Patellar tendon"
    assert client.get(path, headers=tokens["other"]).status_code == 403
