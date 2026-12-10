"""MOCK of Workstream A artifacts (A6 interim checkpoint + A9 config.json).

Creates, in --out (default ./models):
  model.pt     YOLOv8 detection model, 1 class "fracture", RANDOM weights
               (built from the architecture YAML, nothing downloaded). It loads
               and runs exactly like real weights, but its boxes mean nothing;
               at a normal threshold it will usually report no fracture.
  config.json  Same keys A9 will produce, with the real SHA-256 of model.pt.

Replace both files with the interim checkpoint (A6) or final weights (A9) as
soon as they exist. Only model.pt, config.json and model_version change.

Usage:
    python scripts/make_mock_model.py --out models
    python scripts/make_mock_model.py --out models --config-only   # stub backend
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_weights(out: Path, arch: str, seed: int) -> dict[str, str]:
    import torch
    import ultralytics
    from ultralytics import YOLO
    from ultralytics.nn.tasks import DetectionModel

    torch.manual_seed(seed)
    model = YOLO(f"{arch}.yaml", task="detect")
    net = DetectionModel(f"{arch}.yaml", nc=1, verbose=False)
    net.names = {0: "fracture"}
    model.model = net
    weights = out / "model.pt"
    model.save(str(weights))
    return {"torch": torch.__version__, "ultralytics": ultralytics.__version__}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("models"))
    p.add_argument("--arch", default="yolov8n", help="yolov8n (small, fast) or yolov8s")
    p.add_argument("--version", default="ortho-det-v0.0-mock")
    p.add_argument("--threshold", type=float, default=0.25)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--config-only",
        action="store_true",
        help="only write config.json, placeholder hash (CDSS_DETECTOR_BACKEND=stub)",
    )
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    if args.config_only:
        versions: dict[str, str] = {}
        weights_hash = "0" * 64
    else:
        versions = build_weights(args.out, args.arch, args.seed)
        weights_hash = sha256(args.out / "model.pt")

    config = {
        "model_version": args.version,
        "weights_sha256": weights_hash,
        "imgsz": 640,
        "class_names": ["fracture"],
        "conf_threshold": args.threshold,
        "nms_iou": 0.7,
        "max_det": 10,
        "split_sha256": None,
        "library_versions": versions,
        "d2_target_sensitivity": None,
        "mock": True,
        "mock_note": "Random weights (scripts/make_mock_model.py). Not trained.",
    }
    (args.out / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    print(f"wrote {args.out / 'config.json'} (model_version={args.version})")
    if not args.config_only:
        print(f"wrote {args.out / 'model.pt'} sha256={weights_hash}")


if __name__ == "__main__":
    main()
