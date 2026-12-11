"""Unit: overlay (D11), anonymization, configuration and startup (B2, B3)."""

from __future__ import annotations

import json
import os
import stat
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from conftest import SERVICE_KEY, write_model_config
from factory import PATIENT_ID, PATIENT_NAME, make_dataset, to_bytes
from PIL import Image

from app import anonymize, dicom_io
from app.app import create_app
from app.auth import is_valid_service_key
from app.config import Settings, load_model_config, verify_weights
from app.detector import StubDetector, build_detector
from app.errors import ConfigError, StorageUnavailable
from app.overlay import overlay_filename, render_overlay, write_overlay_atomic
from app.schemas import Detection

# ---------- overlay ----------


def test_overlay_filename_rule() -> None:
    assert overlay_filename(12, "ortho-det-v1.0") == "12_ortho-det-v1.0.png"


@pytest.mark.parametrize(
    "version", ["../x", "a/b", "a\\b", "v 1", "", "v1;rm", "v1\n", "x" * 65, "ü"]
)
def test_overlay_filename_rejects_unsafe_versions(version: str) -> None:
    with pytest.raises(ValueError):
        overlay_filename(12, version)


@pytest.mark.parametrize("scan_id", [0, -1, True])
def test_overlay_filename_rejects_bad_scan_id(scan_id: int) -> None:
    with pytest.raises(ValueError):
        overlay_filename(scan_id, "v1")


def test_render_keeps_size_and_draws_box() -> None:
    rgb = np.zeros((200, 300, 3), dtype=np.uint8)
    det = Detection(label="fracture", confidence=0.87, x=0.2, y=0.5, w=0.3, h=0.3)
    img = render_overlay(rgb, [det])
    assert img.size == (300, 200)
    arr = np.asarray(img)
    assert (arr[:, :, 0] > 200).sum() > 100  # red box outline drawn
    assert np.asarray(render_overlay(rgb, [])).max() == 0  # nothing drawn without boxes


def test_overlay_has_no_confidence_labels_d19() -> None:
    """D19: the overlay never shows a confidence value or any text."""
    rgb = np.zeros((300, 400, 3), dtype=np.uint8)
    box = {"label": "fracture", "x": 0.25, "y": 0.4, "w": 0.3, "h": 0.3}
    low = np.asarray(render_overlay(rgb, [Detection(confidence=0.04, **box)]))
    high = np.asarray(render_overlay(rgb, [Detection(confidence=0.99, **box)]))
    assert np.array_equal(low, high)  # the confidence does not change a pixel
    # Only the outline is drawn: inside the box and above it stay untouched.
    assert low[135:205, 115:205].max() == 0  # interior of the box
    assert low[:110, :].max() == 0  # where a label above the box would sit


def test_atomic_write_is_readable_by_others_and_leaves_no_temp(tmp_path: Path) -> None:
    img = Image.new("RGB", (10, 10))
    path = write_overlay_atomic(img, tmp_path, "12_v1.png")
    assert path == tmp_path / "12_v1.png"
    if os.name != "nt":  # Windows has no POSIX permission bits
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o644
    assert [p.name for p in tmp_path.iterdir()] == ["12_v1.png"]
    # Overwrite (re-analysis with the same version) works.
    write_overlay_atomic(Image.new("RGB", (20, 20)), tmp_path, "12_v1.png")
    assert Image.open(path).size == (20, 20)


def test_atomic_write_failure_is_storage_error(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(StorageUnavailable):
        write_overlay_atomic(Image.new("RGB", (5, 5)), missing, "1_v1.png")


# ---------- anonymization ----------


def test_scrub_removes_identifying_and_private_tags() -> None:
    ds = dicom_io.read_dicom(to_bytes(make_dataset()))
    assert PATIENT_NAME in str(ds.PatientName)
    anonymize.scrub(ds)
    assert anonymize.remaining_identifiers(ds) == []
    assert all(not elem.tag.is_private for elem in ds)
    dump = str(ds)
    for secret in (PATIENT_NAME, PATIENT_ID, "19800101", "General Hospital", "SMITH"):
        assert secret not in dump
    # Pixels are untouched.
    dicom_io.validate(ds)
    assert dicom_io.preprocess(ds).width == 160


# ---------- auth ----------


def test_service_key_comparison() -> None:
    assert is_valid_service_key(SERVICE_KEY, SERVICE_KEY)
    assert not is_valid_service_key(None, SERVICE_KEY)
    assert not is_valid_service_key("", SERVICE_KEY)
    assert not is_valid_service_key(SERVICE_KEY + "x", SERVICE_KEY)
    assert not is_valid_service_key("anything", "")


# ---------- configuration ----------


def test_settings_from_env_defaults_and_values() -> None:
    s = Settings.from_env(
        {
            "CDSS_SERVICE_KEY": SERVICE_KEY,
            "ORTHANC_URL": "http://orthanc:8042/",
            "ORTHANC_USERNAME": "u",
            "ORTHANC_PASSWORD": "p",
            "CDSS_REQUEST_TIMEOUT": "12.5",
        }
    )
    assert s.orthanc_url == "http://orthanc:8042"
    assert s.request_timeout == 12.5
    assert s.model_path == Path("/app/models/model.pt")
    assert s.detector_backend == "ultralytics"


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"CDSS_SERVICE_KEY": "short"},
        {"CDSS_SERVICE_KEY": "CHANGE_ME_CDSS_service_key_at_least_32_bytes"},
        {"CDSS_SERVICE_KEY": SERVICE_KEY, "CDSS_REQUEST_TIMEOUT": "abc"},
        {"CDSS_SERVICE_KEY": SERVICE_KEY, "CDSS_REQUEST_TIMEOUT": "-1"},
        {"CDSS_SERVICE_KEY": SERVICE_KEY, "CDSS_DETECTOR_BACKEND": "magic"},
    ],
)
def test_settings_reject_bad_env(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        Settings.from_env(env)


@pytest.mark.parametrize(
    "patch",
    [
        {"model_version": "../v1"},
        {"conf_threshold": 1.5},
        {"conf_threshold": 0},
        {"class_names": []},
        {"weights_sha256": "abc"},
        {"max_det": 0},
    ],
)
def test_model_config_rejects_bad_values(
    tmp_path: Path, patch: dict[str, object]
) -> None:
    with pytest.raises(ConfigError):
        load_model_config(write_model_config(tmp_path / "c.json", **patch))


def test_model_config_keeps_extra_a9_keys(tmp_path: Path) -> None:
    cfg = load_model_config(
        write_model_config(
            tmp_path / "c.json", split_sha256="ab", library_versions={"torch": "2"}
        )
    )
    assert cfg.model_extra == {"split_sha256": "ab", "library_versions": {"torch": "2"}}


def test_missing_or_broken_model_config(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_model_config(tmp_path / "nope.json")
    (tmp_path / "bad.json").write_text("{not json")
    with pytest.raises(ConfigError, match="not valid JSON"):
        load_model_config(tmp_path / "bad.json")


def test_weights_sha_mismatch_refuses_start(settings: Settings) -> None:
    settings.model_path.write_bytes(b"not the right weights")
    with pytest.raises(ConfigError, match="SHA-256 mismatch"):
        verify_weights(settings.model_path, "0" * 64)
    with pytest.raises(ConfigError, match="SHA-256 mismatch"):
        create_app(settings)  # real startup path, no detector injected


def test_missing_weights_refuses_start(settings: Settings) -> None:
    with pytest.raises(ConfigError, match="not found"):
        create_app(settings)


def test_stub_backend_is_marked_and_deterministic(settings: Settings) -> None:
    det = build_detector(
        replace(settings, detector_backend="stub"),
        load_model_config(settings.model_config_path),
    )
    assert isinstance(det, StubDetector)
    assert det.backend == "stub"
    assert det.model_version == "ortho-det-v1.0-stub"
    rgb = np.random.default_rng(1).integers(0, 255, (300, 400, 3), dtype=np.uint8)
    assert det.predict(rgb) == det.predict(rgb)
    for box in det.predict(rgb):
        assert box.confidence > 0.25
        assert 0 <= box.x1 < box.x2 <= 400 and 0 <= box.y1 < box.y2 <= 300


def test_unwritable_overlay_dir_refuses_start(
    settings: Settings, tmp_path: Path
) -> None:
    blocker = tmp_path / "file-not-dir"
    blocker.write_text("x")
    with pytest.raises(OSError):
        create_app(
            replace(settings, overlay_dir=blocker / "sub", detector_backend="stub")
        )


def test_config_json_written_by_mock_script_is_valid() -> None:
    root = Path(__file__).resolve().parents[1]
    path = root / "models" / "config.json"
    if not path.exists():
        pytest.skip("run scripts/make_mock_model.py first")
    cfg = load_model_config(path)
    assert json.loads(path.read_text())["model_version"] == cfg.model_version
