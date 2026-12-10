"""Model loading and prediction (plan B3, B5 step 6).

Two backends:
  * "ultralytics" (production): YOLOv8 weights from Workstream A. Startup
    verifies the SHA-256 from config.json, sets the torch thread count, checks
    the class names and runs a warm-up inference on a blank image.
  * "stub" (development only, until the interim checkpoint from A6 exists):
    deterministic fake boxes derived from the pixel hash, no torch needed.
    Its model_version gets a "-stub" suffix and /internal/health reports
    backend "stub", so a stub result can never pass for a real one.
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from app.config import ModelConfig, Settings, verify_weights
from app.dicom_io import UInt8Array
from app.errors import ConfigError


@dataclass(frozen=True)
class RawBox:
    """Pixel coordinates in the original image.

    (x1, y1) is the top-left corner, (x2, y2) the bottom-right corner.
    """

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


class UltralyticsDetector:
    backend = "ultralytics"

    def __init__(self, weights: Path, cfg: ModelConfig, torch_threads: int) -> None:
        import torch
        from ultralytics import YOLO

        torch.set_num_threads(torch_threads)
        self._cfg = cfg
        self._lock = threading.Lock()  # Ultralytics predictors are not thread-safe
        self._model: Any = YOLO(str(weights), task="detect")

        names = self._model.names
        model_names = [names[i] for i in sorted(names)]
        if model_names != list(cfg.class_names):
            raise ConfigError(
                f"Class names in weights {model_names} do not match "
                f"config.json {cfg.class_names}"
            )

    @property
    def model_version(self) -> str:
        return self._cfg.model_version

    def warm_up(self) -> None:
        blank = np.zeros((self._cfg.imgsz, self._cfg.imgsz, 3), dtype=np.uint8)
        self.predict(blank)

    def predict(self, rgb: UInt8Array) -> list[RawBox]:
        # Ultralytics treats numpy input as BGR. Our channels are identical
        # copies of the gray image, so the flip is a no-op kept for clarity.
        bgr = np.ascontiguousarray(rgb[:, :, ::-1])
        with self._lock:
            results = self._model.predict(
                source=bgr,
                imgsz=self._cfg.imgsz,
                conf=self._cfg.conf_threshold,
                iou=self._cfg.nms_iou,
                max_det=self._cfg.max_det,
                device="cpu",
                verbose=False,
            )
        boxes = results[0].boxes
        xyxy = boxes.xyxy.cpu().numpy().astype(float)
        conf = boxes.conf.cpu().numpy().astype(float)
        cls = boxes.cls.cpu().numpy().astype(int)
        return [
            RawBox(float(b[0]), float(b[1]), float(b[2]), float(b[3]), float(c), int(k))
            for b, c, k in zip(xyxy, conf, cls)
        ]


class StubDetector:
    """Deterministic placeholder. Same image in, same boxes out."""

    backend = "stub"

    def __init__(self, cfg: ModelConfig) -> None:
        self._cfg = cfg

    @property
    def model_version(self) -> str:
        return f"{self._cfg.model_version}-stub"

    def warm_up(self) -> None:
        self.predict(np.zeros((32, 32, 3), dtype=np.uint8))

    def predict(self, rgb: UInt8Array) -> list[RawBox]:
        h, w = rgb.shape[:2]
        d = hashlib.sha256(rgb.tobytes()).digest()
        if d[0] % 2 == 1:
            return []
        boxes: list[RawBox] = []
        for i in range(1 + d[1] % 2):
            bw, bh = w * (0.08 + 0.12 * d[2 + i] / 255), h * (
                0.08 + 0.12 * d[4 + i] / 255
            )
            x1 = (w - bw) * d[6 + i] / 255
            y1 = (h - bh) * d[8 + i] / 255
            lo = self._cfg.conf_threshold
            conf = lo + (0.99 - lo) * (0.2 + 0.8 * d[10 + i] / 255)
            boxes.append(RawBox(x1, y1, x1 + bw, y1 + bh, conf, 0))
        return boxes


def build_detector(settings: Settings, cfg: ModelConfig) -> Detector:
    if settings.detector_backend == "stub":
        stub = StubDetector(cfg)
        stub.warm_up()
        return stub
    verify_weights(settings.model_path, cfg.weights_sha256)
    det = UltralyticsDetector(settings.model_path, cfg, settings.torch_threads)
    det.warm_up()
    return det
