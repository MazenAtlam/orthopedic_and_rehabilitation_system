"""Explainable AI (bonus B2.4): occlusion-sensitivity heatmap.

The image is covered one grid cell at a time with flat grey and the detector is
run again. A cell matters when hiding it lowers the model's evidence: the sum
of box confidences (or the top box, if one dominates). The drop per cell is the
heatmap. It is model-agnostic (no gradients), so it works on the exported YOLO
model as is.

Limits, stated in the UI: it is coarse (grid cells, not pixels), it explains
this model's behaviour rather than anatomy, and a cell can matter because of
artefacts (labels, rulers). It supports review; it is not a diagnosis.
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np
from PIL import Image

from app.detector import RawBox

UInt8Array = np.ndarray


def evidence(boxes: list[RawBox]) -> float:
    return float(sum(b.confidence for b in boxes))


def occlusion_map(
    predict: Callable[[UInt8Array], list[RawBox]], rgb: UInt8Array, grid: int = 5
) -> tuple[np.ndarray, float]:
    """Return (grid x grid map of evidence drop in [0, 1], baseline evidence)."""
    height, width = rgb.shape[:2]
    baseline = evidence(predict(rgb))
    heat = np.zeros((grid, grid), dtype=np.float32)
    if baseline <= 0:
        return heat, baseline
    fill = np.uint8(rgb.mean())
    ys = np.linspace(0, height, grid + 1).astype(int)
    xs = np.linspace(0, width, grid + 1).astype(int)
    for r in range(grid):
        for c in range(grid):
            covered = rgb.copy()
            covered[ys[r] : ys[r + 1], xs[c] : xs[c + 1]] = fill
            drop = baseline - evidence(predict(covered))
            heat[r, c] = max(drop, 0.0) / baseline
    return heat, baseline


def render_heatmap(rgb: UInt8Array, heat: np.ndarray) -> Image.Image:
    """Blend a red heatmap over the radiograph (no text, as for overlays, D19)."""
    height, width = rgb.shape[:2]
    scaled = heat / heat.max() if heat.max() > 0 else heat
    small = Image.fromarray(np.uint8(scaled * 255), mode="L")
    mask = (
        np.asarray(
            small.resize((width, height), Image.Resampling.BILINEAR), dtype=np.float32
        )
        / 255
    )
    base = rgb.astype(np.float32)
    red = np.zeros_like(base)
    red[..., 0] = 255
    alpha = (mask * 0.55)[..., None]
    out = base * (1 - alpha) + red * alpha
    return Image.fromarray(np.uint8(np.clip(out, 0, 255)), mode="RGB")


def summary(heat: np.ndarray, baseline: float) -> dict[str, Any]:
    grid = heat.shape[0]
    if baseline <= 0:
        return {"grid": grid, "explained": False, "cells": [], "max_drop": 0.0}
    order = np.argsort(heat, axis=None)[::-1][:3]
    cells = [
        {
            "row": int(i // grid),
            "col": int(i % grid),
            "drop": round(float(heat.flat[i]), 3),
        }
        for i in order
        if heat.flat[i] > 0
    ]
    return {
        "grid": grid,
        "explained": True,
        "cells": cells,
        "max_drop": round(float(heat.max()), 3),
    }
