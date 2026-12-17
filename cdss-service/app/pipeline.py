"""The analyze pipeline, B5 steps 2 to 10, in order."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from typing import Any

from app import anonymize, dicom_io, explain, overlay, postprocess
from app.config import ModelConfig
from app.detector import Detector
from app.orthanc_client import OrthancClient
from app.schemas import AnalyzeRequest, AnalyzeResponse


@dataclass
class Analyzer:
    orthanc: OrthancClient
    detector: Detector
    model_cfg: ModelConfig
    overlay_dir: Path

    def analyze(self, req: AnalyzeRequest) -> AnalyzeResponse:
        # 2. Study must exist and hold exactly one instance (D12).
        instance_id = self.orthanc.get_single_instance_id(req.orthanc_id)
        # 3. Anonymized copy only, re-scrubbed locally. Kept in memory.
        data = self.orthanc.download_anonymized(instance_id)
        ds = anonymize.scrub(dicom_io.read_dicom(data))
        del data
        # 4. Validate. 5. Preprocess.
        dicom_io.validate(ds)
        image = dicom_io.preprocess(ds)
        del ds
        # 6. Predict at the stored threshold, max_det from config.json.
        probability: float | None = None
        memberships: dict[str, float] | None = None
        assess = getattr(self.detector, "assess", None)
        if assess is not None:
            assessment, raw = assess(image.rgb)
            probability = assessment.fracture_probability
            memberships = assessment.memberships
        else:
            raw = self.detector.predict(image.rgb)
        # 7. Normalize, clamp, sort.
        detections = postprocess.normalize_boxes(
            raw,
            image.width,
            image.height,
            self.model_cfg.class_names,
            self.model_cfg.conf_threshold,
            self.model_cfg.max_det,
        )
        # 8. Finding, confidence, report text (validated by AnalyzeResponse).
        result = postprocess.build_result(
            req.scan_id,
            self.detector.model_version,
            detections,
            image.width,
            image.height,
            probability,
            memberships,
        )
        # 9. Overlay {scan_id}_{model_version}.png, atomic write.
        name = overlay.overlay_filename(req.scan_id, result.model_version)
        overlay.write_overlay_atomic(
            overlay.render_overlay(image.rgb, detections), self.overlay_dir, name
        )
        # 10. Response has no overlay_path (D11).
        return result

    def explain(self, req: AnalyzeRequest, grid: int = 5) -> dict[str, Any]:
        """Occlusion-sensitivity heatmap (B2.4), written next to the overlay."""
        instance_id = self.orthanc.get_single_instance_id(req.orthanc_id)
        ds = anonymize.scrub(
            dicom_io.read_dicom(self.orthanc.download_anonymized(instance_id))
        )
        dicom_io.validate(ds)
        image = dicom_io.preprocess(ds)
        heat, baseline = explain.occlusion_map(self.detector.predict, image.rgb, grid)
        name = overlay.overlay_filename(req.scan_id, self.detector.model_version)
        overlay.write_overlay_atomic(
            explain.render_heatmap(image.rgb, heat),
            self.overlay_dir,
            name.replace(".png", "_xai.png"),
        )
        return {
            "scan_id": req.scan_id,
            "model_version": self.detector.model_version,
            "method": "occlusion-sensitivity",
            **explain.summary(heat, baseline),
        }
