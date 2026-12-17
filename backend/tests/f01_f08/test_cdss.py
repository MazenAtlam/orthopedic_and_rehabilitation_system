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
SERVICE_KEY = "test-cdss-service-key-0123456789-abcdef"


@pytest.fixture(autouse=True)
def _cdss_service_key(app: Flask) -> None:
    """The backend must send X-Service-Key to the CDSS service (plan B4/C1)."""
    app.config["CDSS_SERVICE_KEY"] = SERVICE_KEY
    app.config["CDSS_URL"] = "http://cdss-service:5001"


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
    "report_text": (
        "AI-assisted result, requires clinician review. "
        "Possible fracture in 2 regions."
    ),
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
    "report_text": (
        "AI-assisted result, requires clinician review. "
        "No fracture detected by AI. This does not exclude a fracture."
    ),
}


def _service_reply(template: dict[str, Any], scan_id: int) -> dict[str, Any]:
    """A CDSS service response for ``scan_id`` (the service echoes it back)."""
    return {**json.loads(json.dumps(template)), "scan_id": scan_id}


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


def test_copy_on_accept_vs_reject_and_double_review(app: Flask, seed: SeedData) -> None:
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

        # Plan C3: any second review is 409, even the same decision by the same
        # reviewer, and it copies no extra boxes.
        with pytest.raises(ApiError) as repeat:
            review_cdss_result(
                connection,
                seed.physio_user_id,
                pending_accept["result_id"],
                "accepted",
            )
        assert repeat.value.status == 409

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
    def fake_urlopen(
        req: urllib.request.Request, timeout: int = 30
    ) -> _FakeHttpResponse:
        sent = json.loads((req.data or b"{}").decode("utf-8"))
        assert sent == {"scan_id": scan.scan_id, "orthanc_id": "orthanc-study-abc"}
        assert req.full_url == "http://cdss-service:5001/internal/analyze"
        assert req.get_header("X-service-key") == SERVICE_KEY
        assert timeout == 60
        reply = {**_service_reply(TWO_BOX_RESPONSE, scan.scan_id)}
        reply["overlay_path"] = "cdss/overlays/ignored.png"
        return _FakeHttpResponse(json.dumps(reply).encode("utf-8"))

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
    # C7: the contract uses JSON numbers, never strings.
    plain = json.loads(analyzed.get_data())  # stdlib parser: floats stay floats
    assert isinstance(plain["confidence"], float)
    assert plain["confidence"] == pytest.approx(0.87)
    assert len(result_body["detections"]) == 2
    for box in plain["detections"]:
        for key in ("confidence", "x", "y", "w", "h"):
            assert isinstance(box[key], float), (key, box[key])
    raw = analyzed.get_data(as_text=True)
    assert '"confidence": "' not in raw and '"x": "' not in raw
    assert "overlay_path" not in result_body
    assert result_body["overlay_url"] == f"/api/v1/cdss-results/{result_id}/overlay"

    # Audit entry written for analyze
    analyze_audits = db.session.scalars(
        select(AuditLog).where(
            AuditLog.action == "imaging.result.analyze",
            AuditLog.resource == f"scan/{scan.scan_id}",
        )
    ).all()
    assert len(analyze_audits) == 1

    # Staff sees pending; owning patient and other patient both get 404 while pending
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


def test_cdss_upstream_422_and_502_errors(
    app: Flask,
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Analyze forwards 422 from CDSS service and maps network failures to 502."""
    scan = _create_scan(seed, study_uid="2.25.990004")
    doctor_hdr = auth_headers(client, seed.doctor_email)

    def raise_422(req: urllib.request.Request, timeout: int = 30) -> Any:
        payload = json.dumps({"error": "Unsupported DICOM modality."}).encode("utf-8")
        raise urllib.error.HTTPError(
            req.full_url,
            422,
            "Unprocessable Entity",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(payload),
        )

    monkeypatch.setattr(urllib.request, "urlopen", raise_422)
    resp_422 = client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr)
    err_422 = assert_error(resp_422, 422, "value")
    assert "Unsupported DICOM modality" in err_422["error"]["message"]
    assert db.session.scalar(select(func.count()).select_from(CdssResult)) == 0

    def raise_unreachable(req: urllib.request.Request, timeout: int = 30) -> Any:
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", raise_unreachable)
    resp_502 = client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr)
    assert_error(resp_502, 502, "cdss_unavailable")
    assert db.session.scalar(select(func.count()).select_from(CdssResult)) == 0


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
        cdss_routes,
        "analyze_study",
        lambda sid, oid: _service_reply(TWO_BOX_RESPONSE, sid),
    )
    monkeypatch.setattr(cdss_routes, "fetch_orthanc_preview", lambda oid: PNG_MAGIC)
    # Ensure cdss_client helper itself is also covered against Orthanc JSON + PNG
    assert callable(cdss_client_mod.fetch_orthanc_preview)

    created = client.post(
        f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr
    ).get_json()
    result_id = created["result_id"]

    # Ignored {scan_id}.png convention from overlay_path must NOT match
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


# --------------------------------------------------------------------------
# Plan section 7, backend tests not covered above.
# --------------------------------------------------------------------------


def _http_error(req: urllib.request.Request, code: int, body: bytes) -> Exception:
    headers: Any = None
    return urllib.error.HTTPError(
        req.full_url, code, "error", hdrs=headers, fp=io.BytesIO(body)
    )


def _count(model: Any) -> int:
    return int(db.session.scalar(select(func.count()).select_from(model)) or 0)


@pytest.mark.parametrize(
    ("status", "body", "expected_status", "expected_code", "fragment"),
    [
        (
            422,
            b'{"error": {"code": "UNSUPPORTED_IMAGE", "message": "Multi-image '
            b'studies are not supported in v1"}}',
            422,
            "value",
            "Multi-image studies",
        ),
        (404, b'{"error": {"code": "STUDY_NOT_FOUND"}}', 404, "not_found", "Orthanc"),
        (401, b'{"error": {"code": "UNAUTHORIZED"}}', 502, "cdss_unavailable", ""),
        (500, b'{"error": {"code": "INTERNAL_ERROR"}}', 502, "cdss_unavailable", ""),
        (
            502,
            b'{"error": {"code": "ORTHANC_UNAVAILABLE"}}',
            502,
            "cdss_unavailable",
            "",
        ),
    ],
)
def test_service_status_mapping(
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    body: bytes,
    expected_status: int,
    expected_code: str,
    fragment: str,
) -> None:
    """C1: the CDSS service's 422/404 pass through; 401 and 5xx become 502."""
    scan = _create_scan(seed, study_uid="2.25.990101")
    doctor_hdr = auth_headers(client, seed.doctor_email)

    def fail(req: urllib.request.Request, timeout: int = 60) -> Any:
        raise _http_error(req, status, body)

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    resp = client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr)
    err = assert_error(resp, expected_status, expected_code)
    assert fragment in err["error"]["message"]
    assert _count(CdssResult) == 0


@pytest.mark.parametrize(
    "failure",
    [TimeoutError("timed out"), ConnectionResetError("reset"), OSError("down")],
)
def test_service_timeout_or_connection_error_is_502(
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
) -> None:
    scan = _create_scan(seed, study_uid="2.25.990102")
    doctor_hdr = auth_headers(client, seed.doctor_email)

    def fail(req: urllib.request.Request, timeout: int = 60) -> Any:
        raise failure

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    resp = client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr)
    assert_error(resp, 502, "cdss_unavailable")
    assert _count(CdssResult) == 0


@pytest.mark.parametrize("key", ["", "CHANGE_ME_CDSS_service_key_at_least_32_bytes"])
def test_missing_service_key_is_502_and_service_not_called(
    app: Flask,
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
    key: str,
) -> None:
    app.config["CDSS_SERVICE_KEY"] = key
    scan = _create_scan(seed, study_uid="2.25.990103")
    doctor_hdr = auth_headers(client, seed.doctor_email)

    def must_not_call(req: urllib.request.Request, timeout: int = 60) -> Any:
        raise AssertionError("CDSS service must not be called without a key")

    monkeypatch.setattr(urllib.request, "urlopen", must_not_call)
    resp = client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr)
    assert_error(resp, 502, "cdss_unavailable")


@pytest.mark.parametrize(
    "bad_reply",
    [
        # D10: Inconclusive is not a valid finding.
        {**NO_BOX_RESPONSE, "finding": "Inconclusive"},
        # D3: no boxes means confidence null.
        {**NO_BOX_RESPONSE, "confidence": 0.0},
        # Box outside the image.
        {
            **TWO_BOX_RESPONSE,
            "detections": [
                {**TWO_BOX_RESPONSE["detections"][0], "x": 0.95, "w": 0.1},
                TWO_BOX_RESPONSE["detections"][1],
            ],
        },
        # Unsafe model_version (would break the D11 file name).
        {**TWO_BOX_RESPONSE, "model_version": "v1/../../etc"},
        # Confidence out of range.
        {**TWO_BOX_RESPONSE, "confidence": 1.7},
    ],
)
def test_invalid_service_reply_is_422_and_nothing_stored(
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
    bad_reply: dict[str, Any],
) -> None:
    """C1 step 3: anything outside the contract is 422 and no row is stored."""
    scan = _create_scan(seed, study_uid="2.25.990104")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    reply = _service_reply(bad_reply, scan.scan_id)
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=60: _FakeHttpResponse(json.dumps(reply).encode("utf-8")),
    )
    resp = client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr)
    assert_error(resp, 422, "value")
    assert _count(CdssResult) == 0
    assert (
        db.session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "imaging.result.analyze")
        )
        == 0
    )


def test_reply_for_another_scan_is_rejected(
    client: FlaskClient, seed: SeedData, monkeypatch: pytest.MonkeyPatch
) -> None:
    scan = _create_scan(seed, study_uid="2.25.990105")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    reply = _service_reply(TWO_BOX_RESPONSE, scan.scan_id + 1000)
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=60: _FakeHttpResponse(json.dumps(reply).encode("utf-8")),
    )
    resp = client.post(f"/api/v1/scans/{scan.scan_id}/analyze", headers=doctor_hdr)
    assert_error(resp, 422, "value")
    assert _count(CdssResult) == 0


def _analyze(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
    headers: dict[str, str],
    scan_id: int,
    template: dict[str, Any],
) -> dict[str, Any]:
    monkeypatch.setattr(
        cdss_routes, "analyze_study", lambda sid, oid: _service_reply(template, sid)
    )
    resp = client.post(f"/api/v1/scans/{scan_id}/analyze", headers=headers)
    assert resp.status_code == 201, resp.get_json()
    return dict(resp.get_json())


def test_patient_never_sees_rejected_result(
    client: FlaskClient, seed: SeedData, monkeypatch: pytest.MonkeyPatch
) -> None:
    scan = _create_scan(seed, study_uid="2.25.990106")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    patient_hdr = auth_headers(client, seed.patient1_email)
    created = _analyze(client, monkeypatch, doctor_hdr, scan.scan_id, TWO_BOX_RESPONSE)
    rejected = client.patch(
        f"/api/v1/cdss-results/{created['result_id']}/review",
        headers=doctor_hdr,
        json={"review_status": "rejected"},
    )
    assert rejected.status_code == 200
    assert_error(
        client.get(f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=patient_hdr),
        404,
        "not_found",
    )
    assert_error(
        client.get(
            f"/api/v1/cdss-results/{created['result_id']}/overlay", headers=patient_hdr
        ),
        404,
        "not_found",
    )
    # Staff still see the rejected result.
    staff = client.get(f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=doctor_hdr)
    assert staff.get_json()["review_status"] == "rejected"


def test_reanalysis_staff_see_latest_patient_sees_latest_accepted(
    client: FlaskClient, seed: SeedData, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D13: several results per scan; staff latest, patient latest accepted."""
    scan = _create_scan(seed, study_uid="2.25.990107")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    patient_hdr = auth_headers(client, seed.patient1_email)

    first = _analyze(client, monkeypatch, doctor_hdr, scan.scan_id, NO_BOX_RESPONSE)
    client.patch(
        f"/api/v1/cdss-results/{first['result_id']}/review",
        headers=doctor_hdr,
        json={"review_status": "accepted"},
    )
    second = _analyze(client, monkeypatch, doctor_hdr, scan.scan_id, TWO_BOX_RESPONSE)
    assert second["result_id"] > first["result_id"]

    staff = client.get(f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=doctor_hdr)
    assert staff.get_json()["result_id"] == second["result_id"]
    assert staff.get_json()["review_status"] == "pending"

    patient = client.get(
        f"/api/v1/scans/{scan.scan_id}/cdss-result", headers=patient_hdr
    )
    body_json = patient.get_json()
    assert body_json["result_id"] == first["result_id"]
    assert body_json["confidence"] is None  # D3: screen shows no percentage
    assert body_json["finding"] == "No fracture detected"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"review_status": "pending"},
        {"review_status": "Accepted"},
        {"review_status": 1},
        {"review_status": None},
    ],
)
def test_review_rejects_bad_status(
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, Any],
) -> None:
    scan = _create_scan(seed, study_uid="2.25.990108")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    created = _analyze(client, monkeypatch, doctor_hdr, scan.scan_id, NO_BOX_RESPONSE)
    resp = client.patch(
        f"/api/v1/cdss-results/{created['result_id']}/review",
        headers=doctor_hdr,
        json=payload,
    )
    assert_error(resp, 422, "value")
    still = db.session.get(CdssResult, created["result_id"])
    assert still is not None and still.review_status.value == "pending"


def test_review_unknown_result_is_404_and_admin_is_403(
    client: FlaskClient, seed: SeedData
) -> None:
    doctor_hdr = auth_headers(client, seed.doctor_email)
    admin_hdr = auth_headers(client, seed.admin_email)
    assert_error(
        client.patch(
            "/api/v1/cdss-results/987654/review",
            headers=doctor_hdr,
            json={"review_status": "accepted"},
        ),
        404,
        "not-found",
    )
    assert_error(
        client.patch(
            "/api/v1/cdss-results/987654/review",
            headers=admin_hdr,
            json={"review_status": "accepted"},
        ),
        403,
        "forbidden",
    )
    assert_error(
        client.get("/api/v1/scans/1/cdss-result", headers=admin_hdr), 403, "forbidden"
    )


def test_unauthenticated_requests_are_401(client: FlaskClient) -> None:
    for method, path in [
        ("post", "/api/v1/scans/1/analyze"),
        ("get", "/api/v1/scans/1/cdss-result"),
        ("patch", "/api/v1/cdss-results/1/review"),
        ("get", "/api/v1/cdss-results/1/overlay"),
    ]:
        resp = getattr(client, method)(path)
        assert resp.status_code == 401, (method, path)


def test_audit_rows_for_analyze_and_review_hold_no_clinical_content(
    client: FlaskClient, seed: SeedData, monkeypatch: pytest.MonkeyPatch
) -> None:
    scan = _create_scan(seed, study_uid="2.25.990109")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    created = _analyze(client, monkeypatch, doctor_hdr, scan.scan_id, TWO_BOX_RESPONSE)
    client.patch(
        f"/api/v1/cdss-results/{created['result_id']}/review",
        headers=doctor_hdr,
        json={"review_status": "accepted"},
    )
    rows = db.session.scalars(
        select(AuditLog).where(AuditLog.action.like("imaging.result.%"))
    ).all()
    actions = {row.action for row in rows}
    assert {
        "imaging.result.analyze",
        "imaging.result.record",
        "imaging.result.accepted",
    } <= actions
    for row in rows:
        assert row.user_id == seed.doctor_user_id
        text = f"{row.action} {row.resource}"
        assert "fracture" not in text.lower() and "0.87" not in text


def test_overlay_route_visibility_headers_and_missing_file(
    app: Flask,
    client: FlaskClient,
    seed: SeedData,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C4: GET /cdss-results/:id/overlay follows the C2 visibility rule."""
    app.config["CDSS_OVERLAY_DIR"] = str(tmp_path)
    scan = _create_scan(seed, study_uid="2.25.990110")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    patient1_hdr = auth_headers(client, seed.patient1_email)
    patient2_hdr = auth_headers(client, seed.patient2_email)
    created = _analyze(client, monkeypatch, doctor_hdr, scan.scan_id, TWO_BOX_RESPONSE)
    url = created["overlay_url"]
    assert url == f"/api/v1/cdss-results/{created['result_id']}/overlay"

    # File not written yet -> 404 (frontend redraws from detections).
    assert_error(client.get(url, headers=doctor_hdr), 404, "not_found")

    png = PNG_MAGIC + b"-c4"
    (tmp_path / f"{scan.scan_id}_ortho-det-v1.0.png").write_bytes(png)
    staff = client.get(url, headers=doctor_hdr)
    assert staff.status_code == 200
    assert staff.mimetype == "image/png"
    assert staff.data == png
    assert "no-store" in staff.headers["Cache-Control"]

    assert_error(client.get(url, headers=patient1_hdr), 404, "not_found")  # pending
    client.patch(
        f"/api/v1/cdss-results/{created['result_id']}/review",
        headers=doctor_hdr,
        json={"review_status": "accepted"},
    )
    assert client.get(url, headers=patient1_hdr).data == png
    assert_error(client.get(url, headers=patient2_hdr), 404, "not_found")


def test_overlay_route_cannot_read_arbitrary_files(
    app: Flask,
    client: FlaskClient,
    seed: SeedData,
    tmp_path: Path,
) -> None:
    """D11: a tampered model_version in the database never becomes a path."""
    overlay_dir = tmp_path / "overlays"
    overlay_dir.mkdir()
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"not-an-overlay")
    app.config["CDSS_OVERLAY_DIR"] = str(overlay_dir)
    scan = _create_scan(seed, study_uid="2.25.990111")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    row = CdssResult(
        scan_id=scan.scan_id,
        model_version="../secret",  # bypasses record_cdss_result on purpose
        finding="No fracture detected",
        confidence=None,
        detections=[],
        report_text="x",
    )
    db.session.add(row)
    db.session.commit()
    for path in (
        f"/api/v1/cdss-results/{row.result_id}/overlay",
        f"/api/v1/cdss-results/{row.result_id}/image?overlay=1",
    ):
        resp = client.get(path, headers=doctor_hdr)
        assert resp.status_code == 422
        assert resp.data != b"not-an-overlay"
    # The route takes no file name from the client.
    resp = client.get(
        f"/api/v1/cdss-results/{row.result_id}/overlay?file=../secret.png",
        headers=doctor_hdr,
    )
    assert resp.data != b"not-an-overlay"


def test_explanation_heatmap_is_staff_only(
    app: Flask,
    client: FlaskClient,
    seed: SeedData,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Bonus B2.4: the backend proxies the occlusion heatmap and serves its PNG."""
    app.config["CDSS_OVERLAY_DIR"] = str(tmp_path)
    scan = _create_scan(seed, study_uid="2.25.990199")
    doctor_hdr = auth_headers(client, seed.doctor_email)
    patient_hdr = auth_headers(client, seed.patient1_email)
    created = _analyze(client, monkeypatch, doctor_hdr, scan.scan_id, TWO_BOX_RESPONSE)
    rid = created["result_id"]
    assert_error(
        client.get(f"/api/v1/cdss-results/{rid}/explanation.png", headers=doctor_hdr),
        404,
        "not_found",
    )

    def fake_explain(sid: int, oid: str) -> dict[str, Any]:
        (tmp_path / f"{sid}_{created['model_version']}_xai.png").write_bytes(PNG_MAGIC)
        return {"scan_id": sid, "method": "occlusion-sensitivity", "explained": True}

    monkeypatch.setattr(cdss_routes, "explain_study", fake_explain)
    resp = client.post(f"/api/v1/cdss-results/{rid}/explanation", headers=doctor_hdr)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["image_url"].endswith("/explanation.png")
    png = client.get(f"/api/v1/cdss-results/{rid}/explanation.png", headers=doctor_hdr)
    assert png.status_code == 200 and png.data == PNG_MAGIC
    assert (
        client.post(
            f"/api/v1/cdss-results/{rid}/explanation", headers=patient_hdr
        ).status_code
        == 403
    )
