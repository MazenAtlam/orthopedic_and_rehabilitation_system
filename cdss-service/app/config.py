"""Configuration: environment variables (B2) and the model's config.json (A9)."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.errors import ConfigError

MODEL_VERSION_PATTERN = r"^[A-Za-z0-9.-]+$"
MODEL_VERSION_RE = re.compile(MODEL_VERSION_PATTERN)
MIN_SERVICE_KEY_LENGTH = 32

DetectorBackend = Literal["ultralytics", "stub"]


@dataclass(frozen=True)
class Settings:
    orthanc_url: str
    orthanc_username: str | None
    orthanc_password: str | None
    service_key: str
    model_path: Path
    model_config_path: Path
    overlay_dir: Path
    request_timeout: float
    torch_threads: int
    detector_backend: DetectorBackend
    max_dicom_bytes: int
    log_level: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env

        key = e.get("CDSS_SERVICE_KEY", "")
        if key.upper().startswith("CHANGE_ME"):
            raise ConfigError(
                "CDSS_SERVICE_KEY still holds the .env.example placeholder"
            )
        if len(key) < MIN_SERVICE_KEY_LENGTH:
            raise ConfigError(
                f"CDSS_SERVICE_KEY must be set and at least "
                f"{MIN_SERVICE_KEY_LENGTH} characters long"
            )

        backend = e.get("CDSS_DETECTOR_BACKEND", "ultralytics")
        if backend not in ("ultralytics", "stub"):
            raise ConfigError("CDSS_DETECTOR_BACKEND must be 'ultralytics' or 'stub'")

        return cls(
            orthanc_url=e.get("ORTHANC_URL", "http://orthanc:8042").rstrip("/"),
            orthanc_username=e.get("ORTHANC_USERNAME") or None,
            orthanc_password=e.get("ORTHANC_PASSWORD") or None,
            service_key=key,
            model_path=Path(e.get("CDSS_MODEL_PATH", "/app/models/model.pt")),
            model_config_path=Path(
                e.get("CDSS_MODEL_CONFIG", "/app/models/config.json")
            ),
            overlay_dir=Path(e.get("CDSS_OVERLAY_DIR", "/data/cdss/overlays")),
            request_timeout=_positive_float(e, "CDSS_REQUEST_TIMEOUT", 30.0),
            torch_threads=int(_positive_float(e, "CDSS_TORCH_THREADS", 2)),
            detector_backend=backend,  # type: ignore[arg-type]
            max_dicom_bytes=int(
                _positive_float(e, "CDSS_MAX_DICOM_MB", 100) * 1024 * 1024
            ),
            log_level=e.get("CDSS_LOG_LEVEL", "INFO").upper(),
        )


def _positive_float(e: Mapping[str, str], name: str, default: float) -> float:
    raw = e.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be positive")
    return value


class ModelConfig(BaseModel):
    """Schema of models/config.json written by Workstream A (A7, A9).

    Required keys are what the service needs to run. The other A9 keys
    (split_sha256, library_versions, d2_target_sensitivity, ...) are kept
    as extra fields and are not interpreted here.
    """

    model_config = ConfigDict(extra="allow", frozen=True, protected_namespaces=())

    model_version: str = Field(pattern=MODEL_VERSION_PATTERN, max_length=64)
    weights_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    imgsz: int = Field(ge=32, le=4096)
    class_names: list[str] = Field(min_length=1)
    conf_threshold: float = Field(gt=0.0, lt=1.0)
    nms_iou: float = Field(gt=0.0, le=1.0)
    max_det: int = Field(ge=1, le=300)


def load_model_config(path: Path) -> ModelConfig:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Model config not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Model config is not valid JSON: {path}") from exc
    try:
        return ModelConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"Model config is invalid: {exc}") from exc


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_weights(path: Path, expected_sha256: str) -> None:
    """Refuse to start if the weights file is missing or not the one in config.json."""
    if not path.is_file():
        raise ConfigError(f"Model weights not found: {path}")
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise ConfigError(
            "Model weights SHA-256 mismatch: config.json expects "
            f"{expected_sha256}, file has {actual}. Refusing to start."
        )
