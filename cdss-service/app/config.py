"""Configuration: environment variables (B2) and the model's config.json (A9)."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.errors import ConfigError

MODEL_VERSION_PATTERN = r"^[A-Za-z0-9.-]+$"
MODEL_VERSION_RE = re.compile(MODEL_VERSION_PATTERN)
MIN_SERVICE_KEY_LENGTH = 32


@dataclass(frozen=True)
class Settings:
    orthanc_url: str
    orthanc_username: str | None
    orthanc_password: str | None
    service_key: str
    model_config_path: Path
    overlay_dir: Path
    request_timeout: float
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

        return cls(
            orthanc_url=e.get("ORTHANC_URL", "http://orthanc:8042").rstrip("/"),
            orthanc_username=e.get("ORTHANC_USERNAME") or None,
            orthanc_password=e.get("ORTHANC_PASSWORD") or None,
            service_key=key,
            model_config_path=Path(
                e.get("CDSS_MODEL_CONFIG", "/app/models/config.json")
            ),
            overlay_dir=Path(e.get("CDSS_OVERLAY_DIR", "/data/cdss/overlays")),
            request_timeout=_positive_float(e, "CDSS_REQUEST_TIMEOUT", 30.0),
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
    class_names: list[str] = Field(min_length=1)
    conf_threshold: float = Field(gt=0.0, lt=1.0)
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
