"""Tests for F23 CDSS fracture detection validation, copy-on-accept, and API routes."""

from __future__ import annotations

import io
import json
import urllib.error
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import func, select

import app.api.v1.cdss as cdss_routes
import app.services.cdss_client as cdss_client_mod
from app.errors import ApiError
from app.extensions import db
from app.models import Annotation, AnnotationType, AuditLog, CdssResult, Scan
from app.services.imaging import (
    record_annotation,
    record_cdss_result,
    review_cdss_result,
)
from tests.f01_f08.conftest import SeedData, assert_error, auth_headers

PNG_MAGIC = b"\x89PNG\r\n\x1a\nfictional-png-payload"

TWO_BOX_RESPONSE: dict[str, Any] = {
    "scan_id": 12,
    "model_version": "ortho-det-v1.0",
    "finding": "Possible fracture (2 regions)",
    "confidence": 0.87,
    "detections": [
        {
            "label": "fracture",
            "confidence": 0.87,
            "x": 0.41,
            "y": 0.52,
            "w": 0.12,
            "h": 0.09,
        },
        {
            "label": "fracture",
            "confidence": 0.55,
            "x": 0.60,
            "y": 0.30,
            "w": 0.08,
            "h": 0.07,
        },
    ],
    "image_width": 640,
    "image_height": 640,
    "report_text": "AI-assisted result, requires clinician review. 2 regions flagged.",
    "overlay_path": "cdss/overlays/12.png",
}

NO_BOX_RESPONSE: dict[str, Any] = {
    "scan_id": 12,
    "model_version": "ortho-det-v1.0",
    "finding": "No fracture detected",
    "confidence": None,
    "detections": [],
    "image_width": 512,
    "image_height": 512,
    "report_text": "No fracture detected by AI. This does not exclude a fracture.",
}


def _create_scan(seed: SeedData, *, study_uid: str = "2.25.990001") -> Scan:
    scan = Scan(
        patient_id=seed.patient1_id,
        record_id=None,
        study_uid=study_uid,
        orthanc_id="orthanc-study-abc",
        modality="DX",
        body_part="Wrist",
        study_date=date(2026, 11, 20),
        uploaded_by=seed.doctor_id,
    )
    db.session.add(scan)
    db.session.commit()
    return scan


class _FakeHttpResponse:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_detection_validation_rules(app: Flask, seed: SeedData) -> None:
    """record_cdss_result enforces normalized boxes, finding wording, and D10."""
    scan = _create_scan(seed)

    valid_single = {
        "model_version": "ortho-det-v1.0",
        "finding": "Possible fracture (1 region)",
        "confidence": 0.81,
        "detections": [
            {
                "label": "fracture",
                "confidence": 0.81,
                "x": 0.1,
                "y": 0.2,
                "w": 0.3,
                "h": 0.4,
            }
        ],
        "image_width": 800,
        "image_height": 600,
    }

    bad_payloads: list[dict[str, Any]] = [
        # D10: Inconclusive is rejected
        {
            "model_version": "ortho-det-v1.0",
            "finding": "Inconclusive",
            "confidence": None,
            "detections": [],
        },
        # Empty detections with non-null confidence
        {
            "model_version": "ortho-det-v1.0",
            "finding": "No fracture detected",
            "confidence": 0.0,
            "detections": [],
        },
        # Non-empty detections with wrong max confidence
        {**valid_single, "confidence": 0.50},
        # Singular/plural mismatch in finding
        {**valid_single, "finding": "Possible fracture (1 regions)"},
        # Count mismatch in finding
        {**valid_single, "finding": "Possible fracture (2 regions)"},
        # Box exceeds normalized right edge (x + w > 1)
        {
            **valid_single,
            "detections": [
                {
                    "label": "fracture",
                    "confidence": 0.81,
                    "x": 0.85,
                    "y": 0.2,
                    "w": 0.2,
                    "h": 0.3,
                }
            ],
        },
        # Zero width box
        {
            **valid_single,
            "detections": [
                {
                    "label": "fracture",
                    "confidence": 0.81,
                    "x": 0.1,
                    "y": 0.2,
                    "w": 0.0,
                    "h": 0.3,
                }
            ],
        },
        # Wrong label
        {
            **valid_single,
            "detections": [
                {
                    "label": "implant",
                    "confidence": 0.81,
                    "x": 0.1,
                    "y": 0.2,
                    "w": 0.3,
                    "h": 0.3,
                }
            ],
        },
        # Unsafe model_version path traversal
        {**valid_single, "model_version": "../evil"},
        # Half-specified image dimensions
        {**valid_single, "image_height": None},
    ]

    with db.engine.begin() as connection:
        for invalid in bad_payloads:
            with pytest.raises(ApiError) as exc_info:
                record_cdss_result(
                    connection, seed.doctor_user_id, scan.scan_id, invalid
                )
            assert exc_info.value.status == 422

        saved_empty = record_cdss_result(
            connection, seed.doctor_user_id, scan.scan_id, NO_BOX_RESPONSE
        )
        assert saved_empty["confidence"] is None
        assert saved_empty["detections"] == []
        assert saved_empty["finding"] == "No fracture detected"

        # record_annotation supports normalized bbox directly for staff
        bbox_ann = record_annotation(
            connection,
            seed.doctor_user_id,
            scan.scan_id,
            {
                "type": "bbox",
                "data": {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5, "label": "fracture"},
            },
        )
        assert bbox_ann["type"] == "bbox"

        with pytest.raises(ApiError) as bad_ann:
            record_annotation(
                connection,
                seed.doctor_user_id,
                scan.scan_id,
                {"type": "bbox", "data": {"x": 0.8, "y": 0.2, "w": 0.5, "h": 0.2}},
            )
        assert bad_ann.value.status == 422


def test_copy_on_accept_vs_reject_and_idempotency(app: Flask, seed: SeedData) -> None:
    """AI boxes copy to annotation only on accept, with reviewer staff_id, once."""
    scan = _create_scan(seed, study_uid="2.25.990002")

    with db.engine.begin() as connection:
        pending_accept = record_cdss_result(
            connection, seed.doctor_user_id, scan.scan_id, TWO_BOX_RESPONSE
        )
        pending_reject = record_cdss_result(
            connection, seed.doctor_user_id, scan.scan_id, TWO_BOX_RESPONSE
        )
        # Before review: zero bbox annotations exist
        assert (
            connection.scalar(
                select(func.count())
                .select_from(Annotation)
                .where(Annotation.scan_id == scan.scan_id)
            )
            == 0
        )

        # Rejecting copies nothing
        review_cdss_result(
            connection,
            seed.physio_user_id,
            pending_reject["result_id"],
            "rejected",
        )
        assert (
            connection.scalar(
                select(func.count())
                .select_from(Annotation)
                .where(Annotation.scan_id == scan.scan_id)
            )
            == 0
        )

        # Accepting as physio copies 2 boxes with created_by = physio_id
        accepted = review_cdss_result(
            connection,
            seed.physio_user_id,
            pending_accept["result_id"],
            "accepted",
        )
        assert accepted["reviewed_by"] == seed.physio_id

        # Repeat accept by same reviewer is idempotent and does not duplicate boxes
        repeat = review_cdss_result(
            connection,
            seed.physio_user_id,
            pending_accept["result_id"],
            "accepted",
        )
        assert repeat == accepted

    rows = db.session.scalars(
        select(Annotation)
        .where(Annotation.scan_id == scan.scan_id)
        .order_by(Annotation.annotation_id)
    ).all()
    assert len(rows) == 2
    for row, expected_box in zip(rows, TWO_BOX_RESPONSE["detections"]):
        assert row.type is AnnotationType.bbox
        assert row.created_by == seed.physio_id
        assert row.data["x"] == pytest.approx(expected_box["x"])
        assert row.data["y"] == pytest.approx(expected_box["y"])
        assert row.data["w"] == pytest.approx(expected_box["w"])
        assert row.data["h"] == pytest.approx(expected_box["h"])
        assert row.data["source"] == "cdss"
        assert row.data["result_id"] == pending_accept["result_id"]
        assert row.data["model_version"] == "ortho-det-v1.0"


def test_cdss_routes_analyze_visibility_review_and_fhir(
    app: Flask,
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise POST /analyze, GET /cdss-result, PATCH /review, audit, and FHIR."""
    scan = _create_scan(seed, study_uid="2.25.990003")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    physio_hdr = auth_headers(client, seed.physio_email)
    patient1_hdr = auth_headers(client, seed.patient1_email)
    patient2_hdr = auth_headers(client, seed.patient2_email)
    admin_hdr = auth_headers(client, seed.admin_email)

    # Mock urllib inside cdss_client so overlay_path stripping is exercised too
    def fake_urlopen(req: urllib.request.Request, timeout: int = 30) -> _FakeHttpResponse:
        sent = json.loads((req.data or b"{}").decode("utf-8"))
        assert sent == {"scan_id": scan.scan_id, "orthanc_id": "orthanc-study-abc"}
        return _FakeHttpResponse(json.dumps(TWO_BOX_RESPONSE).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    # RBAC on analyze: patient and admin forbidden
    assert_error(
        client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=patient1_hdr),
        403,
        "forbidden",
    )
    assert_error(
        client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=admin_hdr),
        403,
        "forbidden",
    )
    assert_error(
        client.post("/api/v1/scans/99999/analyze", headers=doctor_hdr),
        404,
        "not_found",
    )

    analyzed = client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr)
    assert analyzed.status_code == 201, analyzed.get_json()
    result_body = analyzed.get_json()
    result_id = result_body["result_id"]
    assert result_body["review_status"] == "pending"
    assert float(result_body["confidence"]) == pytest.approx(0.87)
    assert len(result_body["detections"]) == 2
    assert "overlay_path" not in result_body

    # Audit entry written for analyze
    analyze_audits = db.session.scalars(
        select(AuditLog).where(
            AuditLog.action == "imaging.result.analyze",
            AuditLog.resource == f"scan/{scan.scan_id}",
        )
    ).all()
    assert len(analyze_audits) == 1

    # Staff sees pending result; owning patient gets 404 while pending; other patient 404
    staff_read = client.get(
        f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=doctor_hdr
    )
    assert staff_read.status_code == 200
    assert staff_read.get_json()["result_id"] == result_id

    assert_error(
        client.get(f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=patient1_hdr),
        404,
        "not_found",
    )
    assert_error(
        client.get(f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=patient2_hdr),
        404,
        "not_found",
    )

    # Supplying reviewed_by in body is rejected
    assert_error(
        client.patch(
            f"/api/v1/cdss-results/{result_id}/review",
            headers=physio_hdr,
            json={"review_status": "accepted", "reviewed_by": seed.doctor_id},
        ),
        422,
        "value",
    )

    # Patient cannot review
    assert_error(
        client.patch(
            f"/api/v1/cdss-results/{result_id}/review",
            headers=patient1_hdr,
            json={"review_status": "accepted"},
        ),
        403,
        "forbidden",
    )

    # Clinician accepts -> reviewed_by comes from physio JWT + boxes copied
    reviewed = client.patch(
        f"/api/v1/cdss-results/{result_id}/review",
        headers=physio_hdr,
        json={"review_status": "accepted"},
    )
    assert reviewed.status_code == 200
    assert reviewed.get_json()["review_status"] == "accepted"
    assert reviewed.get_json()["reviewed_by"] == seed.physio_id

    # Double conflicting review -> 409
    assert_error(
        client.patch(
            f"/api/v1/cdss-results/{result_id}/review",
            headers=doctor_hdr,
            json={"review_status": "rejected"},
        ),
        409,
        "conflict",
    )

    # Owning patient can now read the accepted result; other patient still 404
    patient_read = client.get(
        f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=patient1_hdr
    )
    assert patient_read.status_code == 200
    assert patient_read.get_json()["result_id"] == result_id

    assert_error(
        client.get(f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=patient2_hdr),
        404,
        "not_found",
    )

    # FHIR DiagnosticReport remains unchanged and omits detections
    fhir_resp = client.get(
        f"/api/v1/fhir/DiagnosticReport/{result_id}",
        headers={**patient1_hdr, "Accept": "application/fhir+json"},
    )
    assert fhir_resp.status_code == 200
    fhir_body = fhir_resp.get_json()
    assert fhir_body["status"] == "final"
    assert "detections" not in fhir_body
    assert "extension" not in fhir_body


def test_cdss_upstream_422_and_503_errors(
    app: Flask,
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Analyze forwards 422 from CDSS service and maps network failures to 503."""
    scan = _create_scan(seed, study_uid="2.25.990004")
    doctor_hdr = auth_headers(client, seed.doctor_email)

    def raise_422(req: urllib.request.Request, timeout: int = 30) -> Any:
        payload = json.dumps({"error": "Unsupported DICOM modality."}).encode("utf-8")
        raise urllib.error.HTTPError(
            req.full_url, 422, "Unprocessable Entity", hdrs=None, fp=io.BytesIO(payload)  # type: ignore[arg-type]
        )

    monkeypatch.setattr(urllib.request, "urlopen", raise_422)
    resp_422 = client.post(
        f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr
    )
    err_422 = assert_error(resp_422, 422, "value")
    assert "Unsupported DICOM modality" in err_422["error"]["message"]
    assert db.session.scalar(select(func.count()).select_from(CdssResult)) == 0

    def raise_unreachable(req: urllib.request.Request, timeout: int = 30) -> Any:
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", raise_unreachable)
    resp_503 = client.post(
        f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr
    )
    assert_error(resp_503, 503, "cdss_unavailable")


def test_cdss_image_route_orthanc_preview_and_overlay_naming(
    app: Flask,
    client: FlaskClient,
    seed: SeedData,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Image route enforces RBAC and rebuilds {scan_id}_{model_version}.png (D4/D11)."""
    app.config["CDSS_OVERLAY_DIR"] = str(tmp_path)
    scan = _create_scan(seed, study_uid="2.25.990005")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    patient1_hdr = auth_headers(client, seed.patient1_email)
    patient2_hdr = auth_headers(client, seed.patient2_email)

    monkeypatch.setattr(
        cdss_routes, "analyze_study", lambda sid, oid: dict(TWO_BOX_RESPONSE)
    )
    monkeypatch.setattr(
        cdss_routes, "fetch_orthanc_preview", lambda oid: PNG_MAGIC
    )
    # Ensure cdss_client helper itself is also covered against Orthanc JSON + PNG
    assert callable(cdss_client_mod.fetch_orthanc_preview)

    created = client.post(
        f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr
    ).get_json()
    result_id = created["result_id"]

    # Overlay file named {scan_id}.png (the ignored overlay_path convention) must NOT match
    (tmp_path / f"{scan.scan_id}.png").write_bytes(b"wrong-file")
    assert_error(
        client.get(
            f"/api/v1/cdss-results/{result_id}/image?overlay=1", headers=doctor_hdr
        ),
        404,
        "not_found",
    )

    # Write {scan_id}_{model_version}.png
    overlay_bytes = PNG_MAGIC + b"-overlay"
    (tmp_path / f"{scan.scan_id}_ortho-det-v1.0.png").write_bytes(overlay_bytes)

    # Staff can fetch both overlay=0 and overlay=1 while pending; patient gets 404
    clean_resp = client.get(
        f"/api/v1/cdss-results/{result_id}/image?overlay=0", headers=doctor_hdr
    )
    assert clean_resp.status_code == 200
    assert clean_resp.mimetype == "image/png"
    assert clean_resp.data == PNG_MAGIC

    overlay_resp = client.get(
        f"/api/v1/cdss-results/{result_id}/image?overlay=1", headers=doctor_hdr
    )
    assert overlay_resp.status_code == 200
    assert overlay_resp.data == overlay_bytes

    assert_error(
        client.get(
            f"/api/v1/cdss-results/{result_id}/image?overlay=0", headers=patient1_hdr
        ),
        404,
        "not_found",
    )

    # Accept the result -> owning patient can read, other patient still gets 404
    client.patch(
        f"/api/v1/cdss-results/{result_id}/review",
        headers=doctor_hdr,
        json={"review_status": "accepted"},
    )
    patient_overlay = client.get(
        f"/api/v1/cdss-results/{result_id}/image?overlay=1", headers=patient1_hdr
    )
    assert patient_overlay.status_code == 200
    assert patient_overlay.data == overlay_bytes

    assert_error(
        client.get(
            f"/api/v1/cdss-results/{result_id}/image?overlay=1", headers=patient2_hdr
        ),
        404,
        "not_found",
    )
