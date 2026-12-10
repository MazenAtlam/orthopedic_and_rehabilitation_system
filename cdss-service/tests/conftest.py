from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import responses
from flask import Flask
from flask.testing import FlaskClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("YOLO_CONFIG_DIR", "/tmp/ultralytics-test")
os.environ.setdefault("YOLO_OFFLINE", "1")

from app.app import create_app  # noqa: E402
from app.config import Settings  # noqa: E402
from app.detector import RawBox  # noqa: E402
from app.dicom_io import UInt8Array  # noqa: E402
from app.orthanc_client import OrthancClient  # noqa: E402

SERVICE_KEY = "test-service-key-0123456789abcdef-XYZ"
ORTHANC = "http://orthanc.test:8042"
MODEL_VERSION = "ortho-det-v1.0"


class FakeDetector:
    """Returns preset boxes and remembers what it was given."""

    backend = "fake"

    def __init__(self, boxes: list[RawBox] | None = None) -> None:
        self.boxes = boxes or []
        self.calls: list[UInt8Array] = []
        self.raise_exc: Exception | None = None

    @property
    def model_version(self) -> str:
        return MODEL_VERSION

    def predict(self, rgb: UInt8Array) -> list[RawBox]:
        if self.raise_exc is not None:
            raise self.raise_exc
        self.calls.append(rgb.copy())
        return list(self.boxes)


def write_model_config(path: Path, **overrides: Any) -> Path:
    cfg = {
        "model_version": MODEL_VERSION,
        "weights_sha256": "0" * 64,
        "imgsz": 640,
        "class_names": ["fracture"],
        "conf_threshold": 0.25,
        "nms_iou": 0.7,
        "max_det": 10,
    }
    cfg.update(overrides)
    path.write_text(json.dumps(cfg))
    return path


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    cfg = write_model_config(tmp_path / "config.json")
    return Settings(
        orthanc_url=ORTHANC,
        orthanc_username="orthanc",
        orthanc_password="orthanc",
        service_key=SERVICE_KEY,
        model_path=tmp_path / "model.pt",
        model_config_path=cfg,
        overlay_dir=tmp_path / "overlays",
        request_timeout=5.0,
        torch_threads=1,
        detector_backend="ultralytics",
        max_dicom_bytes=20 * 1024 * 1024,
        log_level="INFO",
    )


@pytest.fixture
def detector() -> FakeDetector:
    return FakeDetector()


@pytest.fixture
def app(settings: Settings, detector: FakeDetector) -> Flask:
    orthanc = OrthancClient(
        settings.orthanc_url, "orthanc", "orthanc", 5.0, settings.max_dicom_bytes
    )
    return create_app(settings, detector=detector, orthanc=orthanc)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


@pytest.fixture
def mocked() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield rsps


@pytest.fixture
def auth() -> dict[str, str]:
    return {"X-Service-Key": SERVICE_KEY}


def stub_settings(settings: Settings) -> Settings:
    return replace(settings, detector_backend="stub")


def blank(h: int = 64, w: int = 64) -> UInt8Array:
    return np.zeros((h, w, 3), dtype=np.uint8)
