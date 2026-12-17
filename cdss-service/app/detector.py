"""Detector interface and the OrthoFuzzyNet detector used by the CDSS service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.config import ModelConfig
from app.dicom_io import UInt8Array
from app.fuzzy_model import Assessment, OrthoFuzzyNet, build


@dataclass(frozen=True)
class RawBox:
    """Pixel coordinates in the original image plus a probability in [0, 1]."""

    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float
    class_id: int


class Detector(Protocol):
    @property
    def model_version(self) -> str: ...

    @property
    def backend(self) -> str: ...

    def predict(self, rgb: UInt8Array) -> list[RawBox]: ...


class FuzzyDetector:
    """Runs OrthoFuzzyNet (PyTorch fuzzy rule base) on one radiograph."""

    backend = "pytorch-fuzzy"

    def __init__(self, cfg: ModelConfig) -> None:
        self._cfg = cfg
        extra: dict[str, Any] = cfg.model_extra or {}
        self._net: OrthoFuzzyNet = build(extra.get("fuzzy"))
        self.last: Assessment | None = None

    @property
    def model_version(self) -> str:
        return self._cfg.model_version

    def assess(self, rgb: UInt8Array) -> tuple[Assessment, list[RawBox]]:
        height, width = rgb.shape[:2]
        result = self._net.assess(
            rgb[:, :, 0], self._cfg.conf_threshold, self._cfg.max_det
        )
        sx = width / result.analysed_width
        sy = height / result.analysed_height
        boxes = [
            RawBox(t.x1 * sx, t.y1 * sy, t.x2 * sx, t.y2 * sy, t.probability, 0)
            for t in result.tiles
        ]
        self.last = result
        return result, boxes

    def predict(self, rgb: UInt8Array) -> list[RawBox]:
        return self.assess(rgb)[1]
