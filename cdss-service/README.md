# CDSS service (F23): Workstream B

Lives in `cdss-service/` at the repo root. The Python package is `app/`.

Fracture detection service for the Team 03 Orthopedic and Rehabilitation System.
A separate Flask app in its own container, on the internal Docker network only.
It implements plan section 4 (B1 to B6). The backend routes (Workstream C) call it.

## 1. Where each plan item lives

| Plan item | File |
| --- | --- |
| B1 structure | `app/` with `config`, `auth`, `orthanc_client`, `anonymize`, `dicom_io`, `detector`, `postprocess`, `overlay`, `routes`, `schemas` (+ `pipeline`, `app`, `errors`) |
| B2 configuration | `app/config.py`, Phase 3 block of the root `.env.example` |
| B3 startup (load once, SHA-256 check, threads, warm-up) | `config.verify_weights`, `detector.build_detector`, `app.create_app` |
| B4 endpoints + `X-Service-Key` | `routes.py`, `auth.py`, auth hook in `app.py` |
| B5 analyze pipeline, steps 1 to 10 in order | `pipeline.Analyzer.analyze` (each step commented) |
| B6 error behavior and log rules | `errors.py`, handlers in `app.py` |
| Section 7 unit + service tests | `tests/` (140 tests) |
| Section 9 Docker | `Dockerfile`, `cdss-service` in the root `docker-compose.yml` |

## 2. Model from Workstream A: ortho-det-v1.0

The service runs the trained model `ortho-det-v1.0` (YOLOv8s, FracAtlas). Training records, split files and the model card are in `training/` (see `training/README.md`); they are not copied into the Docker image.

| File | Content |
| --- | --- |
| `models/model.pt` | Trained weights, stored with **Git LFS** (`git lfs install`, then `git lfs pull`). SHA-256 `b63ebc09f9cdcd688d0841918c1081b302b40736301ffd43a0f4dc5982cd23b4`. |
| `models/config.json` | Service form of the training config (`training/artifacts/ortho-det-v1.0/config.json`): threshold 0.035, `max_det` 3 (D18). |
| `training/artifacts/ortho-det-v1.0/model_card.md` | Data, results, limits. Test set: sensitivity 0.905, specificity 0.588. |

**config.json keys the service reads:**

```json
{
  "model_version": "ortho-det-v1.0",
  "weights_sha256": "<64 lowercase hex>",
  "imgsz": 640,
  "class_names": ["fracture"],
  "conf_threshold": 0.035,
  "nms_iou": 0.7,
  "max_det": 3,
  "split_sha256": "...", "library_versions": {...}, "d2_target_sensitivity": 0.85
}
```

The first seven are required and validated. Any other key is kept and ignored. The service refuses to start if `weights_sha256` does not match `model.pt`, or if the class names inside the weights differ from `class_names`. The training notebook writes different key names (`image_size`, `confidence_threshold`, `max_detections`); `tests/test_release_config.py` checks that the two files agree.

**Output rules from the model results:**

- **D18:** `conf_threshold` 0.035 decides whether an image is positive. Only the 3 most confident boxes above it are returned, drawn and counted (`max_det` 3), so the finding reads at most `Possible fracture (3 regions)`.
- **D19:** the overlay draws box outlines only, with no confidence labels or other text. The `confidence` field stays in the response, but no screen shows it.

**Development stand-ins, still available:**

| Stand-in | Use |
| --- | --- |
| `scripts/make_mock_model.py --out /tmp/mock-model` | Random-weight YOLOv8n for tests. It refuses to overwrite the real `models/` files unless given `--force`. |
| `scripts/make_demo_dicoms.py` | Synthetic radiographs, MONOCHROME1 twins, compressed, windowed and invalid files (used by `smoke_test.py`). The real FracAtlas demo set is in `demo/fracatlas/`. |
| `CDSS_DETECTOR_BACKEND=stub` | Deterministic fake boxes, no weights. `model_version` gets `-stub`. Never use it in the demo. |

**Swapping in new weights later:** copy the new weights to `models/model.pt`, update `config.json` with the new SHA-256 (`sha256sum models/model.pt`) and a bumped `model_version`, then restart the container. No code change.

## 3. Choices made here that other workstreams depend on

Tell Hussein, Anas and Amr about these. They are not spelled out in the plan.

1. **Error body:** `{"error": {"code": "UNSUPPORTED_IMAGE", "message": "..."}}`. Codes: `UNAUTHORIZED` 401, `VALIDATION_ERROR` 422, `STUDY_NOT_FOUND` 404, `UNSUPPORTED_IMAGE` 422, `ORTHANC_UNAVAILABLE` 502, `STORAGE_UNAVAILABLE` 502, `INTERNAL_ERROR` 500. Change `app._error` if Hussein's Phase 1 format differs. For a 422, the backend passes `error.message` through. Messages never contain patient data.
2. **`orthanc_id` is validated strictly:** five groups of 8 lowercase hex digits separated by `-` (Orthanc's format). Anything else gives 422 before Orthanc is called. This stops path tricks in the Orthanc URL.
3. **`scan_id`** must be a JSON integer > 0. `"12"`, `12.0` and `true` give 422.
4. **A study with zero instances** gives 422 (same class as the D12 multi-instance case).
5. **Box rounding:** coordinates are rounded to 6 decimals and confidences to 4. `x + w <= 1` and `y + h <= 1` hold exactly in floating point, so the backend can check them without a tolerance.
6. **Threshold rule:** a box counts if `confidence > conf_threshold`, the same strict rule A7 uses.
7. **Overlay files** are written with mode `0644`, so the backend container (another user, read-only mount) can read them. The container runs as uid `10001`.
8. **Two-layer anonymization:** Orthanc's `/anonymize` (`{"KeepPrivateTags": false}`), then PyDICOM removes 43 identifying tags plus private tags again (`anonymize.py`). The identified original (`/instances/{id}/file`) is never requested. A test enforces this.
9. **Preprocessing details** (`dicom_io.py`): modality LUT → VOI (VOI LUT Sequence if present, otherwise Window Center/Width per DICOM PS3.3 C.11.2.1.2) → 8-bit → invert MONOCHROME1 → 3 channels. 8-bit data with no window passes through **unchanged**, so wrapper-made DICOMs give exactly the PNG pixels (A8 parity). Other bit depths with no window are min-max scaled.

## 4. Setup (local, no Docker)

Python 3.12 or newer.

```bash
cd cdss-service
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.14.1" torchvision
pip install -r requirements-dev.txt

git lfs install && git lfs pull                  # real models/model.pt (ortho-det-v1.0)
python scripts/make_demo_dicoms.py --out demo    # demo + invalid DICOMs, demo/manifest.csv
```

## 5. Run the tests

```bash
pytest -q                                  # all 145 tests, about 10 s on CPU
pytest -q -m "not ultralytics"             # without torch: unit + service tests only
black --check app scripts tests wsgi.py
flake8 app scripts tests wsgi.py
mypy app scripts tests wsgi.py
```

Expected: `145 passed` with torch, ultralytics and the LFS weights installed. Without the weights: `144 passed, 1 skipped` (`test_installed_weights_match_config`). flake8 prints nothing. mypy reports `Success: no issues found in 31 source files`.

### Plan section 7 mapped to tests (for the V-Model log)

| Level | Plan check | Test(s) |
| --- | --- | --- |
| Unit | Preprocessing: shape and range | `test_dicom_io::test_output_shape_dtype_and_range` |
| Unit | MONOCHROME1 inversion | `test_dicom_io::test_monochrome1_is_inverted` |
| Unit | VOI LUT applied | `test_voi_window_linear_is_applied`, `test_voi_lut_sequence_is_applied`, `test_voi_window_differs_from_minmax` |
| Unit | Compressed transfer syntax decodes | `test_compressed_transfer_syntaxes_decode[RLE, JPEG 2000]` |
| Unit | Boxes in 0..1, `x+w ≤ 1`, `y+h ≤ 1`, sorted | `test_postprocess::test_converts_*`, `test_x_plus_w_never_exceeds_one_random` (5,000 random boxes), `test_sorted_by_confidence_descending` |
| Unit | Finding and report: 1 box, several, none (`null`) | `test_finding_and_report_text[0,1,2,7]`, `test_result_without_boxes_has_null_confidence` |
| Unit | Overlay has no confidence labels or text (D19) | `test_overlay_has_no_confidence_labels_d19` |
| Unit | Release config matches the training record; weights hash matches | `test_release_config::test_service_config_matches_training_record`, `test_installed_weights_match_config` |
| Unit | Version / file name rejects `../`, spaces, slashes | `test_overlay_filename_rejects_unsafe_versions` |
| Unit | Contract schema rejects `Inconclusive` and bad shapes | `test_response_schema_rejects_contract_violations` |
| Unit | Startup refuses on SHA mismatch / missing weights / bad config | `test_weights_sha_mismatch_refuses_start`, `test_missing_weights_refuses_start`, `test_model_config_rejects_bad_values` |
| Service | Missing or wrong key → 401 | `test_api::test_missing_or_wrong_key_is_401` |
| Service | Bad body → 422 | `test_bad_body_is_422` (15 cases) |
| Service | Non-DICOM, wrong modality, multi-frame, RGB → 422 | `test_bad_files_are_422` |
| Service | Multi-instance → 422 (D12) | `test_multi_instance_study_is_422` |
| Service | Unknown study → 404 | `test_unknown_study_is_404` |
| Service | Orthanc down / timeout / 5xx → 502 | `test_orthanc_unreachable_is_502`, `test_orthanc_error_status_is_502`, `test_orthanc_down_during_download_is_502` |
| Service | Overlay storage gone → 502 | `test_overlay_storage_failure_is_502` |
| Service | Anonymized copy has no identifying tags; original never fetched | `test_scrub_removes_identifying_and_private_tags`, `test_only_anonymize_endpoint_is_used_never_original_file` |
| Service | Unexpected error → generic 500, no patient data in logs | `test_unexpected_error_is_generic_500_without_patient_data`, `test_logs_hold_only_request_id_and_timing` |
| Service | Response matches the section 8 contract, no `overlay_path` | `test_analyze_with_boxes_returns_contract`, `test_analyze_without_boxes_has_null_confidence` |
| Service | 7 boxes above 0.035 give the top 3 and `Possible fracture (3 regions)` (D18) | `test_analyze_keeps_top3_boxes_and_counts_them_d18` |
| Integration | DICOM path matches PNG path (A8 parity) | `test_integration_ultralytics::test_dicom_path_matches_png_path` |
| Integration | Real weights + HTTP Orthanc stand-in, MONOCHROME1 = MONOCHROME2 | `test_end_to_end_over_http` |

## 6. Run the service locally (no Docker)

You need three terminals. In Windows PowerShell, use `$env:NAME="value"` in place of `export`.

```bash
# Terminal 1: Orthanc stand-in (or run the real Orthanc, see section 7)
python scripts/fake_orthanc.py --port 8042

# Terminal 2: the service
export CDSS_SERVICE_KEY="dev-key-0123456789-0123456789-abcdef"
export ORTHANC_URL=http://127.0.0.1:8042 ORTHANC_USERNAME=orthanc ORTHANC_PASSWORD=orthanc
export CDSS_MODEL_PATH=$PWD/models/model.pt CDSS_MODEL_CONFIG=$PWD/models/config.json
export CDSS_OVERLAY_DIR=$PWD/overlays
gunicorn --workers 1 --threads 4 --timeout 120 --bind 127.0.0.1:5001 wsgi:app
#   Windows has no gunicorn: use  flask --app wsgi run --port 5001

# Terminal 3: try it
export CDSS_SERVICE_KEY="dev-key-0123456789-0123456789-abcdef"
python -m app.cli health
python scripts/upload_to_orthanc.py demo/valid/synthetic_00_mono2.dcm   # prints orthanc_id
python -m app.cli analyze --scan-id 12 --orthanc-id <orthanc_id from above>
ls overlays/                                                             # 12_ortho-det-v1.0.png
python scripts/smoke_test.py --demo demo --orthanc http://127.0.0.1:8042 --cdss http://127.0.0.1:5001
```

`smoke_test.py` uploads all 20 manifest cases, checks each status (15 × 200, 5 × 422), validates every 200 against the contract, and checks MONOCHROME1 = MONOCHROME2. It ends with `ALL PASSED`.

With the real weights, synthetic images may or may not get boxes; use `demo/fracatlas/` for meaningful results (`IMG0003395_std.dcm` shows boxes, `IMG0003538_mono1.dcm` shows `No fracture detected`).

The equivalent raw calls (curl):

```bash
curl -s -H "X-Service-Key: $CDSS_SERVICE_KEY" http://127.0.0.1:5001/internal/health
curl -s -X POST http://127.0.0.1:5001/internal/analyze \
  -H "X-Service-Key: $CDSS_SERVICE_KEY" -H "Content-Type: application/json" \
  -d '{"scan_id": 12, "orthanc_id": "<orthanc_id>"}'
```

## 7. Run with Docker (real Orthanc)

From the repo root, with the Phase 3 block of the root `.env` filled in (`CDSS_SERVICE_KEY` of at least 32 characters, `ORTHANC_PASSWORD`). `cdss-service/models/` must hold `model.pt` and `config.json`, and `cdss-service/demo/` the demo set (section 4).

```bash
docker compose --profile imaging config --quiet
docker compose --profile imaging up -d --build
docker compose ps                         # cdss-service becomes "healthy" (up to ~90 s)
docker compose logs cdss-service          # "startup model_version=... backend=ultralytics"

# The service has no published port. Test from inside the container:
docker compose exec cdss-service python -m app.cli health
docker compose exec cdss-service python scripts/smoke_test.py        # ALL PASSED
docker compose exec cdss-service ls -l /data/cdss/overlays

# Manual single case: Orthanc is not published to the host (only Nginx reaches
# it, for the viewer), so upload through the app (Patients → Upload DICOM) or run
# the backend's end-to-end check, which uploads, analyzes and reviews:
docker compose cp cdss-service/demo/valid/synthetic_00_mono2.dcm backend:/tmp/ok.dcm
docker compose exec backend python -m scripts.cdss_e2e /tmp/ok.dcm

# No internet from the service (this must FAIL with a network error)
docker compose exec cdss-service python -c "import urllib.request; urllib.request.urlopen('https://pypi.org', timeout=5)"

# Backend can reach it with the shared key
docker compose exec backend python -c "import os, urllib.request as u; r=u.Request(os.environ['CDSS_URL']+'/internal/health', headers={'X-Service-Key': os.environ['CDSS_SERVICE_KEY']}); print(u.urlopen(r).read())"
```

The backend calls the service like this (Workstream C):

```python
resp = requests.post(f"{CDSS_URL}/internal/analyze",
                     json={"scan_id": scan.id, "orthanc_id": scan.orthanc_id},
                     headers={"X-Service-Key": CDSS_SERVICE_KEY}, timeout=CDSS_TIMEOUT)
# requests.ConnectionError / Timeout / status >= 500  -> 502
# 422 -> 422 with resp.json()["error"]["message"]
# 200 -> validate with app/schemas.py AnalyzeResponse (copy it into the backend), then insert
```

## 8. Not verified in my build environment

- **Docker image build and the real Orthanc container.** Docker Hub was not reachable from my sandbox. The root compose file passes `docker compose config`, and the same code ran under gunicorn against the Orthanc stand-in (smoke test `ALL PASSED`). Run section 7 once on your machine.
- **Pinned versions.** The Dockerfile installs CPU `torch==2.14.1` and `requirements.txt` pins `ultralytics==8.4.233`, the training versions. The image has not been built with these pins yet; if the CPU wheel is missing for Python 3.12, rebuild with `--build-arg TORCH_SPEC=...`.
- **Real weights in the service.** The A8 parity check passed in the training notebook (12 demo files). It has not been rerun inside this service with `models/model.pt`; run `smoke_test.py` and the `demo/fracatlas/` files once after `git lfs pull`.

## Citation

The model was trained and evaluated on FracAtlas (CC BY 4.0). Please cite:

> Abedeen, I., Rahman, M. A., Prottyasha, F. Z., Ahmed, T., Chowdhury, T. M., & Shatabda, S. (2023). FracAtlas: A Dataset for Fracture Classification, Localization and Segmentation of Musculoskeletal Radiographs. *Scientific Data*, 10, 521. https://doi.org/10.1038/s41597-023-02432-4

## Explainability (bonus B2.4)

`POST /internal/explain` (same body as `/internal/analyze`) runs an occlusion-sensitivity analysis: each cell of a 5x5 grid is covered with grey and the model is run again; the drop in total box confidence is the heatmap. The PNG is written as `{scan_id}_{model_version}_xai.png` next to the overlay. It shows what the model relied on, not anatomy, and is for clinician review only.
