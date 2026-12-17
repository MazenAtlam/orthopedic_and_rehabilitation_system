# Phase 1 Design Addendum — CDSS Fracture Detection (YOLOv8s)

This addendum records the approved changes to [Phase 1 System Design (`docs/Phase_1_System_Design.pdf`)](Phase_1_System_Design.pdf) as the Clinical Decision Support System (CDSS, feature F23) moves from image-level classification to bounding-box fracture detection. The original Phase 1 PDF is preserved unchanged.

---

## 1. Summary of changes against Phase 1

| Phase 1 section | Earlier Phase 1 design | Updated design |
| --- | --- | --- |
| **CDSS model** | Generic PyTorch image-level classifier | **Ultralytics YOLOv8s** (`yolov8s.pt` pretrained on COCO, `imgsz = 640`, single class `fracture`) |
| **Table 3 — `cdss_result`** | `finding`, `confidence`, `report_text`, `review_status`, `reviewed_by` | Adds `detections JSONB NOT NULL DEFAULT '[]'`, nullable `image_width INTEGER`, and nullable `image_height INTEGER` (`0003_cdss_detections`). `confidence` remains nullable `FLOAT` and holds the **maximum box confidence** (`NULL` when `detections` is empty). |
| **Table 3 — `annotation`** | `type IN ('arrow', 'length', 'angle', 'note')` | Adds `'bbox'` to `annotation_type_values`. AI boxes are **never** inserted directly because `created_by` references `staff.staff_id`; accepting a `cdss_result` atomically copies each detection into `annotation` with `type = 'bbox'` and `created_by = reviewed_by`. |
| **Result states** | Free-form finding / three-band draft | **Two states only:** `"Possible fracture (1 region)"` / `"Possible fracture (N regions)"` when `N >= 1`, or `"No fracture detected"` with `confidence = null` when `N = 0`. Unreadable or unsupported scans return HTTP `422` without storing a row; there is no `"Inconclusive"` state. |
| **Table 4 — CDSS APIs** | `POST /scans/:id/analyze`, `GET /scans/:id/cdss-result`, `PATCH /cdss-results/:id/review` | Implemented in `backend/app/api/v1/cdss.py`, plus `GET /cdss-results/:id/overlay` (plan C4, the `overlay_url` in every result) and `GET /cdss-results/:id/image?overlay=0\|1` to stream authenticated Orthanc instance previews (`overlay=0`) and pre-rendered overlay PNGs (`overlay=1`). |
| **Overlay files** | `overlay_path` column / path in payload | No `overlay_path` column. Any `overlay_path` returned by the CDSS service is ignored; the backend rebuilds `{scan_id}_{model_version}.png` inside `CDSS_OVERLAY_DIR` (`cdss_overlays` volume) and enforces patient/staff authorization. |
| **Frontend viewer** | Draw ROI inside viewer | HTML5 `<canvas>` overlay (`DetectionOverlay.tsx`) rendered over the authenticated Orthanc instance preview (falling back to `overlay=1`), outside OHIF. Whole-result **Accept / Reject** only (no per-box review). When `confidence` is `null`, no percentage is shown. |
| **HL7 FHIR R4** | `cdss_result` → `DiagnosticReport` | Unchanged (`pending` → `preliminary`, `accepted` → `final`, `rejected` → `entered-in-error`). Bounding-box coordinates are intentionally omitted from FHIR resources. |

---

## 2. Normalized bounding-box coordinate convention

Both `cdss_result.detections` items and `annotation` rows with `type = 'bbox'` store normalized image fractions in `[0, 1]`:

```json
{"label": "fracture", "confidence": 0.87, "x": 0.41, "y": 0.52, "w": 0.12, "h": 0.09}
```

- `x`, `y`: top-left corner of the bounding box as fractions of image width and image height (`0 <= x <= 1`, `0 <= y <= 1`), with origin `(0, 0)` at the top-left of the image and `y` increasing downward.
- `w`, `h`: width and height of the bounding box as fractions of image width and image height (`0 < w <= 1`, `0 < h <= 1`, `x + w <= 1`, `y + h <= 1`).
- For any target canvas or source image dimensions `(W, H)`, pixel coordinates are `(x * W, y * H, w * W, h * H)`.

---

## 3. Recorded training & evaluation decisions (for the `cdss-service` implementation)

The `cdss-service` inference implementation and model training are separate from this schema/API update, and must follow these verified dataset findings and decisions when built:

1. **FracAtlas metadata verification (`dataset.csv`, 4,083 radiographs: 717 fractured, 3,366 non-fractured):**
   - Columns are `image_id, hand, leg, hip, shoulder, mixed, hardware, multiscan, fractured, fracture_count, frontal, lateral, oblique`. **No patient identifier exists**, so true patient-level splitting cannot be verified.
   - `multiscan = 1` (396 images: 80 fractured, 316 non-fractured) marks **single image files containing multiple radiographic exposures/views** (e.g., AP + lateral side-by-side), not a multi-file patient group.
   - The official `Utilities/Fracture Split/{train,valid,test}.csv` covers **fractured images only** with counts **574 / 82 / 61**, and already places all 80 `multiscan = 1` fractured images in `train`. Validation and test contain no shoulder fractures, and validation contains no hip fractures (per-region evaluation covers `hand` and `leg` only).
2. **Split construction (`split.csv` + `split_sha256.txt`, frozen once generated):**
   - **Fractured (717):** follow the official `574 / 82 / 61` split without modification.
   - **Non-fractured (3,366):** place all 316 `multiscan = 1` negatives into `train` only (so validation and test contain single-exposure radiographs in both classes), and split the remaining 3,050 single-exposure negatives `80 / 12 / 8` with a fixed seed stratified by anatomical region (`hand`, `leg`, `hip`, `shoulder`, `mixed`). Never cap validation or test negatives so prevalence stays near the natural ~1:4 ratio.
   - **Training negative cap:** cap training negatives at **1:1** relative to training positives (574 negatives sampled deterministically and stratified by region).
   - **Near-duplicate mitigation:** run perceptual-hash (`pHash`) and pretrained CNN embedding cosine-similarity checks between `valid`/`test` and `train`, moving any near-duplicate matches into `train` and recording `"patient-level separation could not be verified; metrics may be optimistic"` in `MODEL_CARD.md`.
3. **Training, threshold tuning, and artifacts:**
   - Train `yolov8s.pt` at `imgsz = 640` for `30–50` epochs (`epochs = 50`, `patience = 10`, fixed seed) on Colab or Kaggle GPU.
   - Sweep thresholds on **validation only** (from raw predictions at `conf = 0.001`) and pick the **highest** threshold achieving image-level sensitivity `>= 0.90`. If validation specificity at that threshold falls below `0.50`, relax the target to `0.85` and record the fallback in `metrics.json` and `MODEL_CARD.md`.
   - Report box-level `mAP@0.5`, precision, and recall plus image-level sensitivity and specificity with **95% Wilson (and bootstrap) confidence intervals** on the untouched test set.
   - Ship `model.pt` (loaded via `CDSS_MODEL_PATH`), `config.json` (with filename-safe `model_version` bumped whenever weights or threshold change, plus `conf_threshold`), `metrics.json`, `MODEL_CARD.md`, and save overlays as `{scan_id}_{model_version}.png`.
