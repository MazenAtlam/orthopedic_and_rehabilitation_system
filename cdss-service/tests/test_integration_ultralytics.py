"""Integration: real YOLOv8 weights (mock, random), real HTTP to an Orthanc stand-in.

Covers B3 startup (SHA, class names, warm-up), the DICOM/PNG parity check
(A8, run here on synthetic data) and the full analyze path over HTTP.
Skipped when torch/ultralytics are not installed.
"""

from __future__ import annotations

import importlib.util
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import requests
from conftest import SERVICE_KEY, write_model_config
from factory import gradient, make_dicom_bytes, to_bytes, make_dataset
from PIL import Image
from werkzeug.serving import make_server

pytest.importorskip("ultralytics")
pytestmark = pytest.mark.ultralytics

from app import dicom_io  # noqa: E402
from app.app import create_app  # noqa: E402
from app.config import Settings, load_model_config, sha256_file  # noqa: E402
from app.detector import UltralyticsDetector, build_detector  # noqa: E402
from app.errors import ConfigError  # noqa: E402
from app.schemas import AnalyzeResponse  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str) -> object:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def weights(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("model")
    script: Any = _load_script("make_mock_model")
    script.build_weights(out, "yolov8n", 0)
    return out / "model.pt"


@pytest.fixture
def real_settings(settings: Settings, weights: Path, tmp_path: Path) -> Settings:
    cfg = write_model_config(
        tmp_path / "real.json",
        weights_sha256=sha256_file(weights),
        conf_threshold=0.001,  # random weights: very low threshold so boxes exist
        model_version="ortho-det-v0.0-mock",
    )
    return replace(settings, model_path=weights, model_config_path=cfg)


def test_startup_loads_and_warms_up(real_settings: Settings) -> None:
    det = build_detector(
        real_settings, load_model_config(real_settings.model_config_path)
    )
    assert isinstance(det, UltralyticsDetector)
    assert det.model_version == "ortho-det-v0.0-mock"


def test_class_name_mismatch_refuses_start(
    real_settings: Settings, weights: Path, tmp_path: Path
) -> None:
    cfg = write_model_config(
        tmp_path / "bad.json", weights_sha256=sha256_file(weights), class_names=["bone"]
    )
    with pytest.raises(ConfigError, match="Class names"):
        build_detector(
            replace(real_settings, model_config_path=cfg), load_model_config(cfg)
        )


def test_dicom_path_matches_png_path(real_settings: Settings, tmp_path: Path) -> None:
    """A8 parity check: same box count, coordinates and confidence within 1e-3."""
    cfg = load_model_config(real_settings.model_config_path)
    det = UltralyticsDetector(real_settings.model_path, cfg, 1)
    rng = np.random.default_rng(3)
    px = np.clip(
        gradient(640, 480).astype(int) + rng.integers(-30, 30, (480, 640)), 0, 255
    ).astype(np.uint8)

    png = tmp_path / "img.png"
    Image.fromarray(px).save(png)
    from_png = det._model.predict(  # the evaluation path: Ultralytics reads the file
        source=str(png),
        imgsz=cfg.imgsz,
        conf=cfg.conf_threshold,
        iou=cfg.nms_iou,
        max_det=cfg.max_det,
        device="cpu",
        verbose=False,
    )[0].boxes

    ds = dicom_io.read_dicom(make_dicom_bytes(px))
    from_dicom = det.predict(dicom_io.preprocess(ds).rgb)

    assert len(from_dicom) == len(from_png) > 0
    png_xyxy = from_png.xyxy.cpu().numpy()
    png_conf = from_png.conf.cpu().numpy()
    for i, box in enumerate(from_dicom):
        assert np.allclose([box.x1, box.y1, box.x2, box.y2], png_xyxy[i], atol=1e-3)
        assert abs(box.confidence - float(png_conf[i])) < 1e-3


@pytest.fixture
def fake_orthanc() -> Iterator[str]:
    script: Any = _load_script("fake_orthanc")
    app = script.create_fake_orthanc("orthanc", "orthanc")
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def upload(url: str, data: bytes) -> str:
    resp = requests.post(
        f"{url}/instances", data=data, auth=("orthanc", "orthanc"), timeout=10
    )
    resp.raise_for_status()
    study: str = resp.json()["ParentStudy"]
    return study


def test_end_to_end_over_http(real_settings: Settings, fake_orthanc: str) -> None:
    settings = replace(real_settings, orthanc_url=fake_orthanc)
    client = create_app(settings).test_client()  # nothing injected: real startup
    headers = {"X-Service-Key": SERVICE_KEY}

    health = client.get("/internal/health", headers=headers).get_json()
    assert health == {
        "status": "ok",
        "model_version": "ortho-det-v0.0-mock",
        "backend": "ultralytics",
    }

    px = gradient(640, 480)
    mono2 = upload(fake_orthanc, make_dicom_bytes(px))
    mono1 = upload(
        fake_orthanc,
        to_bytes(make_dataset((255 - px).astype(np.uint8), photometric="MONOCHROME1")),
    )

    r2 = client.post(
        "/internal/analyze", headers=headers, json={"scan_id": 1, "orthanc_id": mono2}
    )
    r1 = client.post(
        "/internal/analyze", headers=headers, json={"scan_id": 2, "orthanc_id": mono1}
    )
    assert r2.status_code == 200 and r1.status_code == 200
    a2, a1 = AnalyzeResponse.model_validate(
        r2.get_json()
    ), AnalyzeResponse.model_validate(r1.get_json())
    assert a2.detections == a1.detections  # MONOCHROME1 inverted correctly
    assert (settings.overlay_dir / "1_ortho-det-v0.0-mock.png").is_file()

    missing = client.post(
        "/internal/analyze",
        headers=headers,
        json={
            "scan_id": 3,
            "orthanc_id": "00000000-00000000-00000000-00000000-00000000",
        },
    )
    assert missing.status_code == 404


def test_orthanc_down_end_to_end(real_settings: Settings) -> None:
    settings = replace(
        real_settings, orthanc_url="http://127.0.0.1:9", request_timeout=2.0
    )
    client = create_app(settings).test_client()
    resp = client.post(
        "/internal/analyze",
        headers={"X-Service-Key": SERVICE_KEY},
        json={
            "scan_id": 1,
            "orthanc_id": "00000000-00000000-00000000-00000000-00000000",
        },
    )
    assert resp.status_code == 502
