"""Service tests: HTTP contract of /internal/* with Orthanc mocked (plan section 7)."""

from __future__ import annotations

import logging

import numpy as np
import pytest
import requests
import responses
from conftest import MODEL_VERSION, ORTHANC, SERVICE_KEY, FakeDetector
from factory import (
    INSTANCE_ID,
    INSTANCE_ID_2,
    PATIENT_ID,
    PATIENT_NAME,
    STUDY_ID,
    gradient,
    make_dicom_bytes,
)
from flask.testing import FlaskClient
from PIL import Image

from app.config import Settings
from app.detector import RawBox

BODY = {"scan_id": 12, "orthanc_id": STUDY_ID}
INSTANCES_URL = f"{ORTHANC}/studies/{STUDY_ID}/instances"
ANON_URL = f"{ORTHANC}/instances/{INSTANCE_ID}/anonymize"


def orthanc_ok(mocked: responses.RequestsMock, dicom: bytes | None = None) -> None:
    mocked.get(INSTANCES_URL, json=[{"ID": INSTANCE_ID, "Type": "Instance"}])
    mocked.post(
        ANON_URL,
        body=dicom if dicom is not None else make_dicom_bytes(),
        content_type="application/dicom",
    )


def err(resp_json: dict[str, dict[str, str]]) -> tuple[str, str]:
    return resp_json["error"]["code"], resp_json["error"]["message"]


# ---------- authentication (401) ----------


@pytest.mark.parametrize(
    "headers", [{}, {"X-Service-Key": "wrong"}, {"X-Service-Key": ""}]
)
@pytest.mark.parametrize(
    ("method", "path"), [("get", "/internal/health"), ("post", "/internal/analyze")]
)
def test_missing_or_wrong_key_is_401(
    client: FlaskClient, headers: dict[str, str], method: str, path: str
) -> None:
    resp = getattr(client, method)(path, headers=headers, json=BODY)
    assert resp.status_code == 401
    assert err(resp.get_json())[0] == "UNAUTHORIZED"


def test_health(client: FlaskClient, auth: dict[str, str]) -> None:
    resp = client.get("/internal/health", headers=auth)
    assert resp.status_code == 200
    assert resp.get_json() == {
        "status": "ok",
        "model_version": MODEL_VERSION,
        "backend": "fake",
    }
    assert resp.headers["Cache-Control"] == "no-store"
    assert resp.headers["X-Request-ID"]


def test_unknown_route_is_json_404(client: FlaskClient, auth: dict[str, str]) -> None:
    resp = client.get("/internal/nope", headers=auth)
    assert resp.status_code == 404
    assert err(resp.get_json())[0] == "NOT_FOUND"


# ---------- request validation (422) ----------


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        "text",
        {},
        {"scan_id": 12},
        {"orthanc_id": STUDY_ID},
        {"scan_id": "12", "orthanc_id": STUDY_ID},
        {"scan_id": 12.0, "orthanc_id": STUDY_ID},
        {"scan_id": True, "orthanc_id": STUDY_ID},
        {"scan_id": 0, "orthanc_id": STUDY_ID},
        {"scan_id": -3, "orthanc_id": STUDY_ID},
        {"scan_id": 12, "orthanc_id": ""},
        {"scan_id": 12, "orthanc_id": 5},
        {"scan_id": 12, "orthanc_id": "../../instances/x/file"},
        {"scan_id": 12, "orthanc_id": INSTANCE_ID.upper()},
    ],
)
def test_bad_body_is_422(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    body: object,
) -> None:
    resp = client.post("/internal/analyze", headers=auth, json=body)
    assert resp.status_code == 422
    assert err(resp.get_json())[0] == "VALIDATION_ERROR"
    assert len(mocked.calls) == 0  # Orthanc never contacted


def test_non_json_body_is_422(client: FlaskClient, auth: dict[str, str]) -> None:
    resp = client.post("/internal/analyze", headers=auth, data="scan_id=12")
    assert resp.status_code == 422


# ---------- Orthanc errors (404, 502, 422 multi-instance) ----------


def test_unknown_study_is_404(
    client: FlaskClient, auth: dict[str, str], mocked: responses.RequestsMock
) -> None:
    mocked.get(INSTANCES_URL, status=404, json={"HttpError": "Unknown resource"})
    resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 404
    assert err(resp.get_json())[0] == "STUDY_NOT_FOUND"


@pytest.mark.parametrize(
    "failure",
    [requests.ConnectionError("down"), requests.Timeout("slow")],
)
def test_orthanc_unreachable_is_502(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    failure: Exception,
) -> None:
    mocked.get(INSTANCES_URL, body=failure)
    resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 502
    assert err(resp.get_json())[0] == "ORTHANC_UNAVAILABLE"


@pytest.mark.parametrize("status", [401, 500, 503])
def test_orthanc_error_status_is_502(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    status: int,
) -> None:
    mocked.get(INSTANCES_URL, status=status)
    assert client.post("/internal/analyze", headers=auth, json=BODY).status_code == 502


def test_orthanc_down_during_download_is_502(
    client: FlaskClient, auth: dict[str, str], mocked: responses.RequestsMock
) -> None:
    mocked.get(INSTANCES_URL, json=[{"ID": INSTANCE_ID}])
    mocked.post(ANON_URL, body=requests.ConnectionError("reset"))
    assert client.post("/internal/analyze", headers=auth, json=BODY).status_code == 502


def test_multi_instance_study_uses_middle_slice(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    detector: FakeDetector,
) -> None:
    """CT/MR series: the middle slice by Instance Number is analysed."""
    mocked.get(
        INSTANCES_URL,
        json=[
            {"ID": INSTANCE_ID, "MainDicomTags": {"InstanceNumber": "1"}},
            {"ID": INSTANCE_ID_2, "MainDicomTags": {"InstanceNumber": "2"}},
        ],
    )
    mocked.post(
        f"{ORTHANC}/instances/{INSTANCE_ID_2}/anonymize",
        body=make_dicom_bytes(),
        content_type="application/dicom",
    )
    resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 200, resp.get_json()
    assert len(detector.calls) == 1


def test_empty_study_is_422(
    client: FlaskClient, auth: dict[str, str], mocked: responses.RequestsMock
) -> None:
    mocked.get(INSTANCES_URL, json=[])
    assert client.post("/internal/analyze", headers=auth, json=BODY).status_code == 422


def test_instance_list_accepts_plain_ids(
    client: FlaskClient, auth: dict[str, str], mocked: responses.RequestsMock
) -> None:
    mocked.get(INSTANCES_URL, json=[INSTANCE_ID])
    mocked.post(ANON_URL, body=make_dicom_bytes(), content_type="application/dicom")
    assert client.post("/internal/analyze", headers=auth, json=BODY).status_code == 200


def test_file_too_large_is_422(
    settings: Settings, auth: dict[str, str], mocked: responses.RequestsMock
) -> None:
    from app.app import create_app
    from app.orthanc_client import OrthancClient

    small = OrthancClient(ORTHANC, "orthanc", "orthanc", 5.0, max_bytes=1000)
    client = create_app(settings, detector=FakeDetector(), orthanc=small).test_client()
    orthanc_ok(mocked)
    resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 422
    assert "size limit" in err(resp.get_json())[1]


# ---------- file validation (422) ----------


@pytest.mark.parametrize(
    ("dicom", "fragment"),
    [
        (b"this is not a dicom file at all", "not a DICOM"),
        (make_dicom_bytes(modality="US"), "modality"),
        (make_dicom_bytes(NumberOfFrames=2), "Multi-frame"),
        (make_dicom_bytes(SamplesPerPixel=3), "grayscale"),
    ],
)
def test_bad_files_are_422(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    detector: FakeDetector,
    dicom: bytes,
    fragment: str,
) -> None:
    orthanc_ok(mocked, dicom)
    resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 422
    code, message = err(resp.get_json())
    assert code == "UNSUPPORTED_IMAGE" and fragment in message
    assert detector.calls == []


# ---------- happy paths ----------


def test_analyze_with_boxes_returns_contract(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    detector: FakeDetector,
    settings: Settings,
) -> None:
    px = np.zeros((1200, 1600), dtype=np.uint8)
    detector.boxes = [
        RawBox(960, 360, 1088, 444, 0.55, 0),
        RawBox(656, 624, 848, 732, 0.87, 0),
        RawBox(10, 10, 20, 20, 0.10, 0),  # below threshold 0.25 -> dropped
    ]
    orthanc_ok(mocked, make_dicom_bytes(px))
    resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json() == {
        "scan_id": 12,
        "model_version": MODEL_VERSION,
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
                "x": 0.6,
                "y": 0.3,
                "w": 0.08,
                "h": 0.07,
            },
        ],
        "image_width": 1600,
        "image_height": 1200,
        "report_text": (
            "AI-assisted result, requires clinician review. "
            "Possible fracture in 2 regions."
        ),
    }
    overlay = settings.overlay_dir / f"12_{MODEL_VERSION}.png"
    assert overlay.is_file()
    assert Image.open(overlay).size == (1600, 1200)
    assert [p.name for p in settings.overlay_dir.iterdir()] == [overlay.name]


def test_analyze_without_boxes_has_null_confidence(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    settings: Settings,
) -> None:
    orthanc_ok(mocked)
    resp = client.post(
        "/internal/analyze", headers=auth, json={"scan_id": 15, "orthanc_id": STUDY_ID}
    )
    data = resp.get_json()
    assert resp.status_code == 200
    assert data["finding"] == "No fracture detected"
    assert data["confidence"] is None
    assert data["detections"] == []
    assert data["report_text"].endswith(
        "No fracture detected by AI. This does not exclude a fracture."
    )
    assert "overlay_path" not in data
    assert (settings.overlay_dir / f"15_{MODEL_VERSION}.png").is_file()


def test_detector_gets_original_pixels_not_enhanced(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    detector: FakeDetector,
) -> None:
    px = gradient()
    orthanc_ok(mocked, make_dicom_bytes(px))
    client.post("/internal/analyze", headers=auth, json=BODY)
    (rgb,) = detector.calls
    assert np.array_equal(rgb[..., 0], px)  # DICOM path == PNG pixels (parity)


def test_monochrome1_reaches_detector_inverted(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    detector: FakeDetector,
) -> None:
    px = gradient()
    orthanc_ok(
        mocked, make_dicom_bytes((255 - px).astype(np.uint8), photometric="MONOCHROME1")
    )
    assert client.post("/internal/analyze", headers=auth, json=BODY).status_code == 200
    assert np.array_equal(detector.calls[0][..., 0], px)


def test_only_anonymize_endpoint_is_used_never_original_file(
    client: FlaskClient, auth: dict[str, str], mocked: responses.RequestsMock
) -> None:
    orthanc_ok(mocked)
    client.post("/internal/analyze", headers=auth, json=BODY)
    urls = [c.request.url for c in mocked.calls]
    assert urls == [INSTANCES_URL, ANON_URL]
    assert not any(str(u).endswith("/file") for u in urls)
    anon_call = mocked.calls[1].request
    assert anon_call.method == "POST"
    assert anon_call.headers["Authorization"].startswith("Basic ")


def test_reanalysis_overwrites_same_overlay(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    settings: Settings,
) -> None:
    orthanc_ok(mocked)
    for _ in range(2):
        assert (
            client.post("/internal/analyze", headers=auth, json=BODY).status_code == 200
        )
    assert len(list(settings.overlay_dir.iterdir())) == 1


# ---------- 500 and log hygiene ----------


def test_unexpected_error_is_generic_500_without_patient_data(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    detector: FakeDetector,
    caplog: pytest.LogCaptureFixture,
) -> None:
    detector.raise_exc = RuntimeError(f"boom for {PATIENT_NAME}")
    orthanc_ok(mocked)
    with caplog.at_level(logging.INFO, logger="cdss"):
        resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 500
    assert resp.get_json() == {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "Internal error in the CDSS service",
        }
    }
    assert "RuntimeError" in caplog.text
    assert PATIENT_NAME not in caplog.text and "boom" not in caplog.text


def test_logs_hold_only_request_id_and_timing(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    detector: FakeDetector,
    caplog: pytest.LogCaptureFixture,
) -> None:
    detector.boxes = [RawBox(10, 10, 50, 50, 0.9, 0)]
    orthanc_ok(mocked)
    with caplog.at_level(logging.DEBUG):
        resp = client.post(
            "/internal/analyze", headers={**auth, "X-Request-ID": "req-123"}, json=BODY
        )
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "req-123"
    text = caplog.text
    assert "request_id=req-123" in text and "duration_ms=" in text
    for forbidden in (
        PATIENT_NAME,
        PATIENT_ID,
        STUDY_ID,
        INSTANCE_ID,
        "Possible fracture",
        "AI-assisted",
        SERVICE_KEY,
    ):
        assert forbidden not in text


def test_overlay_storage_failure_is_502(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    settings: Settings,
) -> None:
    orthanc_ok(mocked)
    settings.overlay_dir.rmdir()  # storage disappeared after startup
    resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 502
    assert err(resp.get_json())[0] == "STORAGE_UNAVAILABLE"
    settings.overlay_dir.mkdir()


def test_overlay_dir_created_at_startup(
    client: FlaskClient, settings: Settings
) -> None:
    assert settings.overlay_dir.is_dir()


def test_analyze_keeps_top3_boxes_and_counts_them_d18(
    settings: Settings, auth: dict[str, str], mocked: responses.RequestsMock
) -> None:
    """D18: threshold 0.035 decides; only the 3 most confident boxes are returned,
    drawn and counted, so 7 raw boxes give "Possible fracture (3 regions)"."""
    from conftest import write_model_config

    from app.app import create_app
    from app.orthanc_client import OrthancClient

    write_model_config(settings.model_config_path, conf_threshold=0.035, max_det=3)
    confs = [0.05, 0.30, 0.04, 0.12, 0.60, 0.036, 0.20]
    det = FakeDetector(
        [RawBox(10 * i, 10, 10 * i + 8, 18, c, 0) for i, c in enumerate(confs)]
    )
    det.boxes.append(RawBox(200, 10, 208, 18, 0.035, 0))  # equal to threshold: dropped
    orthanc = OrthancClient(
        settings.orthanc_url, "orthanc", "orthanc", 5.0, settings.max_dicom_bytes
    )
    client = create_app(settings, detector=det, orthanc=orthanc).test_client()
    orthanc_ok(mocked, make_dicom_bytes(np.zeros((100, 300), dtype=np.uint8)))

    resp = client.post("/internal/analyze", headers=auth, json=BODY)
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert body["finding"] == "Possible fracture (3 regions)"
    assert body["report_text"].endswith("Possible fracture in 3 regions.")
    assert [d["confidence"] for d in body["detections"]] == [0.6, 0.3, 0.2]
    assert body["confidence"] == 0.6
