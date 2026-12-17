"""Boxes, finding and report text (plan B5 steps 7 and 8, D3, D10).

Box convention (contract for backend, Anas and FHIR docs):
    x, y = top-left corner, w, h = width and height,
    all as fractions of the ORIGINAL image width/height, in [0, 1],
    with x + w <= 1 and y + h <= 1 guaranteed exactly (no float overshoot).
Values are rounded to 6 decimals; confidences to 4 decimals.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from app.detector import RawBox
from app.schemas import (
    NO_FRACTURE_FINDING,
    NO_FRACTURE_REPORT_LINE,
    REPORT_PREFIX,
    AnalyzeResponse,
    Detection,
)

COORD_DECIMALS = 6
CONF_DECIMALS = 4


def normalize_boxes(
    raw: Sequence[RawBox],
    width: int,
    height: int,
    class_names: Sequence[str],
    threshold: float,
    max_det: int,
) -> list[Detection]:
    if width <= 0 or height <= 0:
        raise ValueError("image size must be positive")
    out: list[Detection] = []
    for box in raw:
        # Same rule as threshold selection in A7: positive if conf > threshold.
        if not box.confidence > threshold:
            continue
        x1 = _clamp(min(box.x1, box.x2), 0.0, float(width))
        x2 = _clamp(max(box.x1, box.x2), 0.0, float(width))
        y1 = _clamp(min(box.y1, box.y2), 0.0, float(height))
        y2 = _clamp(max(box.y1, box.y2), 0.0, float(height))
        if x2 <= x1 or y2 <= y1:
            continue  # degenerate after clamping (box fully outside the image)
        x, w = _fraction_pair(x1, x2, width)
        y, h = _fraction_pair(y1, y2, height)
        label = (
            class_names[box.class_id]
            if 0 <= box.class_id < len(class_names)
            else class_names[0]
        )
        conf = round(_clamp(box.confidence, 0.0, 1.0), CONF_DECIMALS)
        out.append(Detection(label=label, confidence=conf, x=x, y=y, w=w, h=h))
    out.sort(key=lambda d: d.confidence, reverse=True)
    return out[:max_det]


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def _fraction_pair(lo_px: float, hi_px: float, size: int) -> tuple[float, float]:
    start = round(lo_px / size, COORD_DECIMALS)
    length = round((hi_px - lo_px) / size, COORD_DECIMALS)
    start = _clamp(start, 0.0, 1.0)
    length = _clamp(length, 0.0, 1.0)
    # Rounding or binary floats can push start + length past 1 by one ulp.
    while start + length > 1.0:
        length = math.nextafter(length, 0.0)
    return start, length


def build_finding(n_boxes: int) -> str:
    if n_boxes == 0:
        return NO_FRACTURE_FINDING
    return f"Possible fracture ({n_boxes} {'region' if n_boxes == 1 else 'regions'})"


def build_report_text(
    n_boxes: int,
    probability: float | None = None,
    memberships: dict[str, float] | None = None,
) -> str:
    if n_boxes == 0:
        lines = [f"{REPORT_PREFIX} {NO_FRACTURE_REPORT_LINE}"]
    else:
        noun = "region" if n_boxes == 1 else "regions"
        lines = [f"{REPORT_PREFIX} Possible fracture in {n_boxes} {noun}."]
    if probability is not None:
        lines.append(f"Fracture probability: {round(probability * 100)}%.")
    if memberships:
        labels = {
            "gap": "cortical gap",
            "edges": "edge strength",
            "texture": "trabecular irregularity",
            "bone": "bone coverage",
        }
        parts = [
            f"{labels[key]} {round(value * 100)}%"
            for key, value in memberships.items()
            if key in labels
        ]
        lines.append(
            "Fuzzy rule inputs at the strongest region: " + ", ".join(parts) + "."
        )
    return "\n".join(lines)


def build_result(
    scan_id: int,
    model_version: str,
    detections: list[Detection],
    width: int,
    height: int,
    probability: float | None = None,
    memberships: dict[str, float] | None = None,
) -> AnalyzeResponse:
    n = len(detections)
    return AnalyzeResponse(
        scan_id=scan_id,
        model_version=model_version,
        finding=build_finding(n),
        confidence=max(d.confidence for d in detections) if detections else None,
        detections=detections,
        image_width=width,
        image_height=height,
        report_text=build_report_text(n, probability, memberships),
    )
