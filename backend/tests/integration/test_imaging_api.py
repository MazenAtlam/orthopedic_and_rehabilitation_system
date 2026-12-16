"""Phase 3 imaging API: upload, access control, viewer gateway, CDSS review, notes."""

from __future__ import annotations

import json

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

    def list_studies(self) -> list[dict[str, Any]]:
        return [
            {
                "id": key,
                "study_uid": inspect_dicom(files[0]).study_uid if files else None,
                "instances": len(files),
            }
            for key, files in self.studies.items()
        ]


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
    # C7: measurement values come back as JSON numbers.
    # (stdlib json: the test client's parser would turn floats into Decimal)
    assert isinstance(json.loads(created.get_data())["data"]["value"], float)
    assert isinstance(json.loads(listed.get_data())[-1]["data"]["value"], float)
    assert client.get(path, headers=tokens["other"]).status_code == 403


def test_annotated_key_image_saved_to_patient_record(client, tokens, people, services):
    """Bonus B2: the annotated viewer image is stored with the study and record."""
    import base64

    patient = people[0]
    scan_id = upload(client, tokens["staff"], patient, build_series(2, 16)).json[
        "scan_id"
    ]
    path = f"/api/v1/scans/{scan_id}/key-images"
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8"
        b"\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\xa1\xb3\x9b\x9d\x00\x00\x00\x00"
        b"IEND\xaeB`\x82"
    )
    body = {
        "image": "data:image/png;base64," + base64.b64encode(png).decode(),
        "title": "Femur length",
        "note": "Measured on axial slice",
    }
    assert client.post(path, headers=tokens["patient"], json=body).status_code == 403
    assert client.post(path, headers=tokens["admin"], json=body).status_code == 403
    bad = client.post(
        path, headers=tokens["staff"], json={"image": "data:image/png;base64,AAAA"}
    )
    assert bad.status_code == 422
    created = client.post(path, headers=tokens["staff"], json=body)
    assert created.status_code == 201, created.json
    image_url = created.json["image_url"]

    listed = client.get(path, headers=tokens["patient"])
    assert listed.status_code == 200 and listed.json[0]["title"] == "Femur length"
    assert client.get(path, headers=tokens["other"]).status_code == 403
    assert client.get(path, headers=tokens["admin"]).status_code == 403

    image = client.get(image_url, headers=tokens["patient"])
    assert image.status_code == 200 and image.mimetype == "image/png"
    assert image.data == png
    assert client.get(image_url, headers=tokens["other"]).status_code == 403

    key_id = created.json["key_image_id"]
    assert (
        client.delete(
            f"/api/v1/key-images/{key_id}", headers=tokens["patient"]
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/key-images/{key_id}", headers=tokens["staff"]
        ).status_code
        == 204
    )
    assert client.get(path, headers=tokens["staff"]).json == []


def test_doctor_removes_study_everywhere(client, tokens, people, services):
    """C6: a doctor removes a study; it leaves lists, the viewer gate and FHIR."""
    patient = people[0]
    study_uid = generate_uid()
    scan_id = upload(
        client, tokens["staff"], patient, build_series(2, 16, study_uid=study_uid)
    ).json["scan_id"]
    viewer = client.application.test_client()
    assert (
        viewer.get(
            f"/api/v1/scans/{scan_id}/viewer-token", headers=tokens["patient"]
        ).status_code
        == 200
    )
    gateway = "/api/v1/viewer/authorize"
    uri = {"X-Original-URI": f"/dicom-web/studies/{study_uid}/series"}
    assert viewer.get(gateway, headers=uri).status_code == 204

    path = f"/api/v1/scans/{scan_id}"
    assert client.delete(path, headers=tokens["patient"]).status_code == 403
    assert client.delete(path, headers=tokens["admin"]).status_code == 403
    assert client.delete(path, headers=tokens["staff"]).status_code == 204
    assert client.delete(path, headers=tokens["staff"]).status_code == 404

    listed = client.get(
        f"/api/v1/scans?patient_id={patient}", headers=tokens["staff"]
    ).json
    assert scan_id not in {item["scan_id"] for item in listed}
    assert (
        client.get(
            f"/api/v1/scans/{scan_id}/viewer-token", headers=tokens["staff"]
        ).status_code
        == 404
    )
    assert client.get(f"{path}/annotations", headers=tokens["staff"]).status_code == 404
    # The live viewer cookie stops working at once.
    assert viewer.get(gateway, headers=uri).status_code == 403
    fhir = client.get(
        f"/api/v1/fhir/ImagingStudy?patient={patient}", headers=tokens["staff"]
    ).json
    ids = {entry["resource"]["id"] for entry in fhir.get("entry", [])}
    assert str(scan_id) not in ids


def test_image_lab_series_volume_and_qc(client, tokens, people, services):
    """S1.29-S1.42 support: hierarchy/metadata, spacing, voxel grid and QC."""
    import numpy as np

    patient = people[0]
    scan_id = upload(client, tokens["staff"], patient, build_series(6, 16)).json[
        "scan_id"
    ]
    meta = client.get(f"/api/v1/scans/{scan_id}/series", headers=tokens["patient"])
    assert meta.status_code == 200, meta.json
    body = json.loads(meta.get_data())
    assert body["dimensions"] == {"slices": 6, "rows": 16, "columns": 16}
    assert body["spacing_mm"] == {"slice": 2.0, "row": 1.0, "column": 1.0}
    assert body["modality"] == "CT" and body["is_volume"] is True
    assert body["encoding"]["dtype"] == "int16"
    assert body["series"][0]["instance_count"] == 6
    assert body["study"]["series_count"] == 1
    assert body["display"]["units"] == "HU"
    assert "equipment" not in body  # patients get clinical metadata only
    assert (
        client.get(
            f"/api/v1/scans/{scan_id}/series", headers=tokens["other"]
        ).status_code
        == 403
    )

    raw = client.get(f"/api/v1/scans/{scan_id}/volume.bin", headers=tokens["staff"])
    assert raw.status_code == 200
    grid = np.frombuffer(raw.data, dtype="<i2").reshape(6, 16, 16)
    # Air outside the leg, bone (about 1200 HU) in the centre of the first slice.
    assert grid[0, 0, 0] < -900 and grid[0, 8, 8] > 200

    qc = client.get(f"/api/v1/scans/{scan_id}/qc", headers=tokens["staff"])
    assert qc.status_code == 200 and qc.json["status"] == "pass"
    assert (
        client.get(f"/api/v1/scans/{scan_id}/qc", headers=tokens["patient"]).status_code
        == 403
    )


def test_bone_segmentation_and_stl_export(client, tokens, people, services):
    """B2.1 bone segmentation and B2.2 3D model (STL) export."""
    import struct

    import numpy as np

    scan_id = upload(client, tokens["staff"], people[0], build_series(6, 16)).json[
        "scan_id"
    ]
    seg = client.get(f"/api/v1/scans/{scan_id}/segmentation", headers=tokens["staff"])
    assert seg.status_code == 200, seg.json
    body = json.loads(seg.get_data())
    assert body["threshold"] == 250.0 and body["bone_voxels"] > 0
    assert 0 < body["bone_fraction"] < 0.5 and body["bone_volume_ml"] > 0
    mask = client.get(
        f"/api/v1/scans/{scan_id}/segmentation.bin", headers=tokens["staff"]
    )
    grid = np.frombuffer(mask.data, dtype="u1").reshape(6, 16, 16)
    assert grid[1, 8, 8] == 1 and grid[1, 0, 0] == 0
    stl = client.get(f"/api/v1/scans/{scan_id}/bone.stl", headers=tokens["staff"])
    assert stl.status_code == 200 and stl.mimetype == "model/stl"
    (triangles,) = struct.unpack("<I", stl.data[80:84])
    assert triangles > 0 and len(stl.data) == 84 + 50 * triangles
    assert (
        client.get(
            f"/api/v1/scans/{scan_id}/segmentation", headers=tokens["patient"]
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/scans/{scan_id}/segmentation",
            headers=tokens["staff"],
            query_string={"threshold": "x"},
        ).status_code
        == 422
    )


def test_image_lab_qc_flags_missing_slices(client, tokens, people, services):
    patient = people[0]
    files = build_series(6, 16)
    del files[3]  # a gap in the series
    scan_id = upload(client, tokens["staff"], patient, files).json["scan_id"]
    report = client.get(f"/api/v1/scans/{scan_id}/qc", headers=tokens["staff"]).json
    codes = {issue["code"] for issue in report["issues"]}
    assert report["status"] == "warn"
    assert {"missing_slices", "uneven_slice_gaps"} <= codes


def test_lab_area_measurement_is_saved_with_points(client, tokens, people, services):
    patient = people[0]
    scan_id = upload(client, tokens["staff"], patient, build_series(2, 16)).json[
        "scan_id"
    ]
    path = f"/api/v1/scans/{scan_id}/annotations"
    payload = {
        "type": "area",
        "data": {
            "value": 12.5,
            "unit": "mm²",
            "points": [[1, 1], [5, 1], [5, 4]],
            "plane": "axial",
            "slice": 0,
        },
    }
    created = client.post(path, headers=tokens["staff"], json=payload)
    assert created.status_code == 201, created.json
    bad = client.post(
        path, headers=tokens["staff"], json={**payload, "data": {"points": [["x", 1]]}}
    )
    assert bad.status_code == 422
    annotation_id = created.json["annotation_id"]

    # SB2: the author can edit the note and delete the measurement; others cannot.
    edited = client.patch(
        f"/api/v1/annotations/{annotation_id}",
        headers=tokens["staff"],
        json={"note": "Cortical gap at the distal radius"},
    )
    assert edited.status_code == 200, edited.json
    assert edited.json["note"] == "Cortical gap at the distal radius"
    assert (
        client.patch(
            f"/api/v1/annotations/{annotation_id}",
            headers=tokens["patient"],
            json={"note": "x"},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/annotations/{annotation_id}", headers=tokens["patient"]
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/annotations/{annotation_id}", headers=tokens["staff"]
        ).status_code
        == 204
    )
    listed = client.get(path, headers=tokens["staff"]).json
    assert all(item["annotation_id"] != annotation_id for item in listed)
    assert (
        client.delete(
            f"/api/v1/annotations/{annotation_id}", headers=tokens["staff"]
        ).status_code
        == 404
    )


def test_storage_consistency_finds_missing_and_orphan_studies(
    client, tokens, people, services
):
    """B3.5: the database and the PACS are compared both ways."""
    pacs, _ = services
    patient = people[0]
    kept = upload(client, tokens["staff"], patient, build_series(2, 16)).json
    lost = upload(client, tokens["staff"], patient, build_series(2, 16)).json
    report = client.get(
        "/api/v1/admin/storage-consistency", headers=tokens["admin"]
    ).json
    assert not any(
        m["scan_id"] in (kept["scan_id"], lost["scan_id"])
        for m in report["missing_in_pacs"]
    )
    lost_key = next(
        k
        for k in pacs.studies
        if inspect_dicom(pacs.studies[k][0]).study_uid == lost["study_uid"]
    )
    del pacs.studies[lost_key]
    pacs.studies["orphan-study"] = build_series(1, 16)
    report = client.get(
        "/api/v1/admin/storage-consistency", headers=tokens["admin"]
    ).json
    assert report["consistent"] is False
    assert [
        m["scan_id"]
        for m in report["missing_in_pacs"]
        if m["scan_id"] == lost["scan_id"]
    ] == [lost["scan_id"]]
    assert any(
        o["orthanc_id"] == "orphan-study" and o["instances"] == 1
        for o in report["orphans_in_pacs"]
    )
    assert (
        client.get(
            "/api/v1/admin/storage-consistency", headers=tokens["staff"]
        ).status_code
        == 403
    )
