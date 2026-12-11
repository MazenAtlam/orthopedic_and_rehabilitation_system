"""Release check: models/config.json is the service form of ortho-det-v1.0.

Guards the hand-over from Workstream A: the service config must carry the
training threshold and weights hash, with the D18 box limit. Skipped when the
file is absent (for example in a fresh clone before the model is installed).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.config import load_model_config, sha256_file

ROOT = Path(__file__).resolve().parents[1]
SERVICE_CFG = ROOT / "models" / "config.json"
TRAINING_CFG = ROOT / "training" / "artifacts" / "ortho-det-v1.0" / "config.json"
WEIGHTS = ROOT / "models" / "model.pt"

pytestmark = pytest.mark.skipif(
    not SERVICE_CFG.is_file(), reason="models/config.json not installed"
)


def test_service_config_matches_training_record() -> None:
    cfg = load_model_config(SERVICE_CFG)
    assert cfg.model_version == "ortho-det-v1.0"
    assert cfg.conf_threshold == 0.035
    assert cfg.max_det == 3  # D18
    assert cfg.class_names == ["fracture"]
    if TRAINING_CFG.is_file():
        trained = json.loads(TRAINING_CFG.read_text(encoding="utf-8"))
        assert cfg.weights_sha256 == trained["weights_sha256"]
        assert cfg.conf_threshold == trained["confidence_threshold"]
        assert cfg.nms_iou == trained["nms_iou"]
        assert cfg.imgsz == trained["image_size"]


def test_installed_weights_match_config() -> None:
    # A Git LFS pointer file (small text) means `git lfs pull` was not run.
    if not WEIGHTS.is_file() or WEIGHTS.stat().st_size < 1_000_000:
        pytest.skip("model.pt not installed (run `git lfs pull`)")
    assert sha256_file(WEIGHTS) == load_model_config(SERVICE_CFG).weights_sha256
