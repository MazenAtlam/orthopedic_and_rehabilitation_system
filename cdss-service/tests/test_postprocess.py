"""Unit: box conversion, finding and report text (plan section 7, B5 steps 7-8)."""

from __future__ import annotations

import random

import pytest
from pydantic import ValidationError

from app.detector import RawBox
from app.postprocess import (
    build_finding,
    build_report_text,
    build_result,
    normalize_boxes,
)
from app.schemas import AnalyzeResponse, Detection

NAMES = ["fracture"]


def norm(
    boxes: list[RawBox],
    w: int = 1600,
    h: int = 1200,
    thr: float = 0.25,
    max_det: int = 10,
) -> list[Detection]:
    return normalize_boxes(boxes, w, h, NAMES, thr, max_det)


def test_converts_xyxy_pixels_to_top_left_and_size_fractions() -> None:
    (d,) = norm([RawBox(656, 624, 848, 732, 0.87, 0)])
    assert (d.x, d.y, d.w, d.h) == (0.41, 0.52, 0.12, 0.09)
    assert d.label == "fracture" and d.confidence == 0.87


def test_sorted_by_confidence_descending() -> None:
    out = norm([RawBox(0, 0, 10, 10, c, 0) for c in (0.3, 0.9, 0.55)])
    assert [d.confidence for d in out] == [0.9, 0.55, 0.3]


def test_boxes_outside_image_are_clamped() -> None:
    (d,) = norm([RawBox(-50, -20, 1700, 1300, 0.9, 0)])
    assert (d.x, d.y, d.w, d.h) == (0.0, 0.0, 1.0, 1.0)


def test_box_fully_outside_image_is_dropped() -> None:
    assert norm([RawBox(1700, 10, 1800, 20, 0.9, 0)]) == []


def test_threshold_is_strictly_greater_than() -> None:
    assert norm([RawBox(0, 0, 10, 10, 0.25, 0)], thr=0.25) == []
    assert len(norm([RawBox(0, 0, 10, 10, 0.2501, 0)], thr=0.25)) == 1


def test_max_det_keeps_highest_confidences() -> None:
    out = norm([RawBox(0, 0, 10, 10, 0.3 + i / 100, 0) for i in range(20)], max_det=3)
    assert [d.confidence for d in out] == [0.49, 0.48, 0.47]


def test_swapped_corners_are_handled() -> None:
    (d,) = norm([RawBox(848, 732, 656, 624, 0.87, 0)])
    assert (d.x, d.y, d.w, d.h) == (0.41, 0.52, 0.12, 0.09)


def test_x_plus_w_never_exceeds_one_random() -> None:
    rnd = random.Random(42)
    for _ in range(5000):
        w, h = rnd.randint(1, 5000), rnd.randint(1, 5000)
        x1, y1 = rnd.uniform(-10, w), rnd.uniform(-10, h)
        box = RawBox(x1, y1, rnd.uniform(x1, w + 10), rnd.uniform(y1, h + 10), 0.9, 0)
        for d in norm([box], w=w, h=h):
            assert 0.0 <= d.x <= 1.0 and 0.0 <= d.w <= 1.0
            assert 0.0 <= d.y <= 1.0 and 0.0 <= d.h <= 1.0
            assert d.x + d.w <= 1.0 and d.y + d.h <= 1.0


def test_right_edge_box_exact_sum() -> None:
    (d,) = norm([RawBox(1 / 3 * 3, 0, 3, 3, 0.9, 0)], w=3, h=3)
    assert d.x + d.w <= 1.0


@pytest.mark.parametrize(
    ("n", "finding", "report_tail"),
    [
        (
            0,
            "No fracture detected",
            "No fracture detected by AI. This does not exclude a fracture.",
        ),
        (1, "Possible fracture (1 region)", "Possible fracture in 1 region."),
        (2, "Possible fracture (2 regions)", "Possible fracture in 2 regions."),
        (7, "Possible fracture (7 regions)", "Possible fracture in 7 regions."),
    ],
)
def test_finding_and_report_text(n: int, finding: str, report_tail: str) -> None:
    assert build_finding(n) == finding
    report = build_report_text(n)
    assert report.startswith("AI-assisted result, requires clinician review.")
    assert report.endswith(report_tail)


def test_result_with_boxes_matches_contract_mock() -> None:
    dets = norm(
        [RawBox(656, 624, 848, 732, 0.87, 0), RawBox(960, 360, 1088, 444, 0.55, 0)]
    )
    r = build_result(12, "ortho-det-v1.0", dets, 1600, 1200)
    assert r.finding == "Possible fracture (2 regions)"
    assert r.confidence == 0.87
    assert (
        r.report_text == "AI-assisted result, requires clinician review. "
        "Possible fracture in 2 regions."
    )
    dumped = r.model_dump(mode="json")
    assert set(dumped) == {
        "scan_id",
        "model_version",
        "finding",
        "confidence",
        "detections",
        "image_width",
        "image_height",
        "report_text",
    }
    assert "overlay_path" not in dumped


def test_result_without_boxes_has_null_confidence() -> None:
    r = build_result(15, "ortho-det-v1.0", [], 1400, 1050)
    assert r.confidence is None
    assert r.finding == "No fracture detected"
    assert r.detections == []
    assert r.model_dump(mode="json")["confidence"] is None
    assert r.report_text == (
        "AI-assisted result, requires clinician review. "
        "No fracture detected by AI. This does not exclude a fracture."
    )


GOOD = {
    "scan_id": 12,
    "model_version": "ortho-det-v1.0",
    "finding": "Possible fracture (1 region)",
    "confidence": 0.8,
    "detections": [
        {"label": "fracture", "confidence": 0.8, "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}
    ],
    "image_width": 100,
    "image_height": 100,
    "report_text": (
        "AI-assisted result, requires clinician review. "
        "Possible fracture in 1 region."
    ),
}


@pytest.mark.parametrize(
    "patch",
    [
        {"finding": "Inconclusive"},
        {"finding": "Possible fracture (1 regions)"},
        {"finding": "Possible fracture (2 regions)"},
        {"confidence": None},
        {"confidence": 0.9},
        {"confidence": 1.2},
        {"model_version": "../etc"},
        {"model_version": "v 1"},
        {"report_text": "Possible fracture."},
        {
            "detections": [
                {
                    "label": "fracture",
                    "confidence": 0.8,
                    "x": 0.9,
                    "y": 0.1,
                    "w": 0.2,
                    "h": 0.2,
                }
            ]
        },
    ],
)
def test_response_schema_rejects_contract_violations(patch: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        AnalyzeResponse.model_validate({**GOOD, **patch})


def test_response_schema_accepts_valid() -> None:
    AnalyzeResponse.model_validate(GOOD)
