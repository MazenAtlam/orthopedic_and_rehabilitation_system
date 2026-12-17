"""OrthoFuzzyNet (PyTorch fuzzy rule base) and its service contract."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest
import torch

from app import dicom_io
from app.app import create_app
from app.config import load_model_config
from app.detector import FuzzyDetector
from app.fuzzy_model import OrthoFuzzyNet
from conftest import ORTHANC, write_model_config
from factory import INSTANCE_ID, STUDY_ID, make_dicom_bytes

ROOT = Path(__file__).resolve().parents[1]
REAL_CONFIG = ROOT / "models" / "config.json"
DEMO = ROOT / "demo" / "fracatlas"


def fuzzy_config(path: Path) -> Path:
    real = json.loads(REAL_CONFIG.read_text(encoding="utf-8"))
    return write_model_config(path, **real)


def cracked_bone() -> np.ndarray:
    """A bright bone shaft on dark soft tissue with a dark crack across it."""
    image = np.full((240, 240, 3), 40, dtype=np.uint8)
    image[:, 80:160] = 200
    image[118:122, 80:160] = 30
    return image


def test_model_is_a_torch_module_with_fixed_kernels() -> None:
    net = OrthoFuzzyNet()
    assert isinstance(net, torch.nn.Module)
    assert not net.training
    buffers = dict(net.named_buffers())
    assert {"gauss", "log", "sobel"} <= set(buffers)


def test_detector_is_deterministic_and_bounded(settings) -> None:
    cfg = load_model_config(fuzzy_config(settings.model_config_path))
    detector = FuzzyDetector(cfg)
    image = cracked_bone()
    first, boxes = detector.assess(image)
    second, again = detector.assess(image)
    assert boxes == again and first.fracture_probability == second.fracture_probability
    assert 0.0 <= first.fracture_probability <= 1.0
    assert len(boxes) <= cfg.max_det
    for box in boxes:
        assert 0 <= box.x1 < box.x2 <= image.shape[1]
        assert cfg.conf_threshold <= box.confidence <= 1


@pytest.mark.parametrize("size", [(12, 8), (64, 64), (720, 500)])
def test_uniform_image_has_zero_probability(settings, size) -> None:
    detector = FuzzyDetector(
        load_model_config(fuzzy_config(settings.model_config_path))
    )
    result, boxes = detector.assess(np.full((*size, 3), 140, dtype=np.uint8))
    assert boxes == [] and result.fracture_probability == 0.0


def test_demo_radiographs_are_mostly_classified_correctly() -> None:
    detector = FuzzyDetector(load_model_config(REAL_CONFIG))
    rows = list(csv.DictReader((DEMO / "demo_manifest.csv").open()))
    correct = 0
    for row in rows:
        ds = dicom_io.read_dicom((DEMO / row["dicom_file"]).read_bytes())
        result, _ = detector.assess(dicom_io.preprocess(ds).rgb)
        correct += (result.fracture_probability >= 0.5) == (row["fractured"] == "1")
    assert correct >= len(rows) - 2


def test_service_reports_probability(settings, mocked, auth) -> None:
    fuzzy_config(settings.model_config_path)
    pixels = cracked_bone()[:, :, 0]
    mocked.get(f"{ORTHANC}/studies/{STUDY_ID}/instances", json=[{"ID": INSTANCE_ID}])
    mocked.post(
        f"{ORTHANC}/instances/{INSTANCE_ID}/anonymize",
        body=make_dicom_bytes(pixels),
        content_type="application/dicom",
    )
    client = create_app(settings).test_client()
    assert (
        client.get("/internal/health", headers=auth).json["backend"] == "pytorch-fuzzy"
    )
    response = client.post(
        "/internal/analyze", headers=auth, json={"scan_id": 1, "orthanc_id": STUDY_ID}
    )
    assert response.status_code == 200, response.json
    body = response.json
    assert body["model_version"] == "ortho-fuzzy-v1.0"
    assert "Fracture probability:" in body["report_text"]
    assert (settings.overlay_dir / "1_ortho-fuzzy-v1.0.png").is_file()
