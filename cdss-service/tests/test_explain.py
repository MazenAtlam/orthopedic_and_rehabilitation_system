"""Bonus B2.4: occlusion-sensitivity explanation."""

from __future__ import annotations

import numpy as np
import responses
from conftest import FakeDetector
from flask.testing import FlaskClient
from PIL import Image
from test_api import BODY, orthanc_ok

from app.config import Settings
from app.detector import RawBox
from app.explain import occlusion_map, summary


def bright_spot_model(rgb: np.ndarray) -> list[RawBox]:
    """Confidence equals how bright the top-left quarter is: that is the evidence."""
    h, w = rgb.shape[:2]
    conf = float(rgb[: h // 2, : w // 2].mean()) / 255
    return [RawBox(0, 0, w / 2, h / 2, conf, 0)] if conf > 0.05 else []


def test_occlusion_map_points_at_the_evidence() -> None:
    rgb = np.zeros((100, 100, 3), dtype=np.uint8)
    rgb[:50, :50] = 255
    heat, baseline = occlusion_map(bright_spot_model, rgb, grid=4)
    assert baseline > 0.9
    assert heat[:2, :2].min() > 0.1 and heat[2:, 2:].max() == 0
    info = summary(heat, baseline)
    assert info["explained"] and {(c["row"], c["col"]) for c in info["cells"]} <= {
        (0, 0),
        (0, 1),
        (1, 0),
        (1, 1),
    }


def test_no_finding_means_nothing_to_explain() -> None:
    heat, baseline = occlusion_map(lambda rgb: [], np.zeros((40, 40, 3), np.uint8))
    assert baseline == 0 and summary(heat, baseline)["explained"] is False


def test_explain_endpoint_writes_heatmap(
    client: FlaskClient,
    auth: dict[str, str],
    mocked: responses.RequestsMock,
    detector: FakeDetector,
    settings: Settings,
) -> None:
    orthanc_ok(mocked)
    detector.boxes = [RawBox(10, 10, 60, 60, 0.8, 0)]
    resp = client.post("/internal/explain", headers=auth, json=BODY)
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert body["method"] == "occlusion-sensitivity" and body["scan_id"] == 12
    files = list(settings.overlay_dir.glob("*_xai.png"))
    assert len(files) == 1
    assert Image.open(files[0]).mode == "RGB"
