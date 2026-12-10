# CDSS screen contract (F24, Anas)

Hand-over from Workstream D of the Phase 3 CDSS plan. The backend routes (C1 to C4) and the screen are implemented and tested; use this to retest against the real backend.

Every response below is real: the 15 files in [`fixtures/`](fixtures/) were captured on December 10, 2026 from the running backend calling the running CDSS service (stub detector) and Orthanc. Each file holds the request, the role, the HTTP status, a note on what the screen should do, and the exact body. They are ready for Jest `mockResolvedValue` / `mockRejectedValue`.

## 1. Routes the screen uses

All paths are under `/api/v1` and need the JWT. Errors are always `{"error": {"code": "...", "message": "..."}}`.

| Call | Who | Success | Errors |
| --- | --- | --- | --- |
| `POST /scans/:id/analyze` | Staff | `201` with the new result (`pending`) | `403` not staff, `404` unknown scan or study missing in Orthanc, `422` file rejected (message from the service), `502` service down or timed out |
| `GET /scans/:id/cdss-result` | Staff, patient | `200` latest result | `404` none yet, or not visible to this user |
| `PATCH /cdss-results/:id/review` | Staff | `200` updated result | `403`, `404`, `409` already reviewed, `422` bad body |
| `GET /cdss-results/:id/overlay` | Staff, patient | `200 image/png` | `404` not visible or file missing |
| `GET /cdss-results/:id/image?overlay=0\|1` | Staff, patient | `200 image/png` | as above (`overlay=0` is the Orthanc preview, `overlay=1` the same PNG as `/overlay`) |

Review body: `{"review_status": "accepted"}` or `{"review_status": "rejected"}`. Never send `reviewed_by`: the backend refuses it with `422` (decision D15).

Analyze can take up to about 60 s on CPU. Nginx allows 120 s for `/api/`, and the axios client has no timeout, so do not add one below 90 s.

## 2. Result object

```json
{
  "result_id": 3,
  "scan_id": 2,
  "model_version": "ortho-det-v1.0",
  "finding": "Possible fracture (2 regions)",
  "confidence": 0.8136,
  "detections": [
    {"label": "fracture", "confidence": 0.8136, "x": 0.586955, "y": 0.152757, "w": 0.098353, "h": 0.094118},
    {"label": "fracture", "confidence": 0.665, "x": 0.021625, "y": 0.532403, "w": 0.080941, "h": 0.106824}
  ],
  "image_width": 1024,
  "image_height": 1280,
  "report_text": "AI-assisted result, requires clinician review. Possible fracture in 2 regions.",
  "review_status": "pending",
  "reviewed_by": null,
  "created_at": "2026-12-10T16:06:25.929834Z",
  "overlay_url": "/api/v1/cdss-results/3/overlay"
}
```

- **Boxes:** `x`, `y` = top-left corner; `w`, `h` = size. All are fractions of the image width and height, in 0 to 1, with `x + w ≤ 1` and `y + h ≤ 1`. Pixels at any display size `(W, H)` are `(x·W, y·H, w·W, h·H)`. Detections are sorted by confidence, highest first. The key order inside a detection is not fixed (the database stores JSONB).
- **`finding`** has exactly two forms (D10): `Possible fracture (1 region)` / `Possible fracture (N regions)`, or `No fracture detected`. There is no `Inconclusive` state.
- **`confidence`** is the highest box confidence, or `null` when there are no boxes (D3).
- **`overlay_url`** is new since your type was written. Add `overlay_url: string;` to `CdssResult` in `src/types/index.ts`.

## 3. Screen states

| State | Fixture | What to show |
| --- | --- | --- |
| Not analyzed | `01_not_analyzed` (404) | "Not analyzed yet". Staff: the Run AI button. |
| Running | (while `POST /analyze` is in flight) | "Analyzing…", button disabled. |
| Pending, staff | `02`, `03` | Boxes, percentage, `report_text`, the disclaimer, Accept and Reject. |
| Pending, patient | `04` (404) | Exactly like "not analyzed". Never reveal that a result exists. |
| Accepted | `05`, `07` (patient), `09` (no boxes) | Boxes and status. No review buttons for anyone. |
| Accepted, no boxes | `09` | **No percentage at all** (never "0%" or "normal"). Show `report_text`: it says the AI does not exclude a fracture. |
| Rejected, staff | `10` | Status "rejected" (greyed). Staff may run the analysis again (D13). |
| Rejected or foreign, patient | `08`, `11` (404) | Like "not analyzed". |
| Error: file rejected | `12`, `13` (422) | Show `error.message` as is, e.g. "Multi-image studies are not supported in v1…". Nothing was stored. |
| Error: service down | `15` (502) | Show `error.message` and a Retry. |
| Error: already reviewed | `06` (409) | Show `error.message`, then refetch `GET /cdss-result` to show the current status. |
| Error: forbidden | `14` (403) | Only by mistake (patients never see the button). |

Rules (plan section 6):

- Staff see Accept, Reject and the disclaimer. Patients see accepted results only, with no review buttons.
- Draw boxes on a canvas over the image preview, using the normalized coordinates, or show the overlay PNG.
- The disclaimer line "AI-assisted result, requires clinician review." must always be visible next to any result.

## 4. Implementation in the merged branch

The CDSS screen is `src/features/imaging/CdssResultPanel.tsx`, shown inside the patient chart (F21) next to the OHIF viewer. Against the rules above:

| Rule | Status |
| --- | --- |
| Boxes over the image (normalized coordinates) | Done: `DetectionOverlay.tsx` + `detectionGeometry.ts`, with a show/hide toggle |
| No percentage when `confidence` is `null` | Done (tested with fixture 09) |
| Backend error messages shown as is | Done (`extractApiError`) |
| Refresh after `409` | Done (tested) |
| Disclaimer always visible | Done (`AI-assisted result, requires clinician review.`) |
| Patients see accepted results only, no buttons | Done (the API filters; the UI guards too) |
| Study selection | Done: the patient chart lists the patient's own studies (`GET /scans?patient_id=`) |
| `overlay_url` and `detections` in the type | Done |

## 5. Retest against the real backend

1. Start the stack: `docker compose --profile imaging up -d --build`.
2. Make a scan that the AI can analyze (the seeded demo scan points to a fictional Orthanc study and returns 422). Either upload `cdss-service/demo/valid/synthetic_00_mono2.dcm` from the patient chart, or:
   ```powershell
   docker compose cp cdss-service/demo/valid/synthetic_00_mono2.dcm backend:/tmp/ok.dcm
   docker compose exec backend python -m scripts.cdss_e2e /tmp/ok.dcm
   ```
   The script prints the new `scan_id`; it also leaves one accepted result on that scan.
3. In the browser, check each row of section 3 as staff (`doctor1@hcis.test`), the patient (`patient1@hcis.test`) and the other patient (`patient2@hcis.test`). The demo password is in `backend/scripts/seed.py`.
4. To see boxes while the real weights are not ready, set `CDSS_DETECTOR_BACKEND=stub` in `.env` and run `docker compose up -d cdss-service`. Stub results carry `-stub` in `model_version`. Set it back to `ultralytics` afterwards.
