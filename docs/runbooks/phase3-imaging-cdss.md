# Runbook — Phase 3 Imaging and CDSS

Orthopedic and Rehabilitation System, Team 03. This runbook covers the DICOM and AI part: Orthanc (PACS), the OHIF viewer, the CDSS fracture-detection service and the web screens. Phase 2 setup is in the Phase 2 runbook.

> University prototype. The AI output is decision support only and is never shown to a patient before a clinician accepts it.

## 1. What runs where

| Service | Image / code | Reachable from the browser? |
| --- | --- | --- |
| `orthanc` | `orthancteam/orthanc:26.8.2` with the DICOMweb and OHIF plugins (`imaging/orthanc/orthanc.json`) | **No.** Only through Nginx at `/ohif/` and `/dicom-web/`, after the viewer check. Port 4242 (DICOM protocol) is open for imaging devices. |
| `cdss-service` | `cdss-service/` (Flask + PyTorch fuzzy model on CPU, see `cdss-service/README.md`) | **No.** It is on the `imaging_internal` network only, with no published port and no internet. Only the backend calls `POST /internal/analyze`, with the `X-Service-Key` header. |
| `backend` | `/api/v1/scans…` routes in `backend/app/api/v1/imaging.py` (upload, viewer, notes) and `backend/app/api/v1/cdss.py` (AI analyze, result, review, overlay) | Yes, through Nginx at `/api/` |
| `nginx` | `nginx/default.conf.template` | Yes, port 80 |

### How the viewer is protected

1. The web app calls `GET /api/v1/scans/:id/viewer-token`. The backend checks the role and the patient's ownership. It then sets an HttpOnly cookie `vt_<scan_id>` holding a 10-minute JWT for that study only. The JWT is signed with a separate key, so it cannot be used as an API token.
2. The page embeds `/ohif/viewer?StudyInstanceUIDs=<uid>`.
3. For every `/ohif/` and `/dicom-web/` request, Nginx calls `/api/v1/viewer/authorize` (`auth_request`). The backend allows a DICOMweb request only when the study UID in the path or query is covered by a valid viewer cookie. Searches without a study UID (for example by PatientID) are refused.
4. Nginx then forwards the request to Orthanc and adds Orthanc's Basic credentials (`ORTHANC_BASIC_AUTH`).
5. A viewer cookie stops working as soon as the user's password is reset, like every other token of that account.

### How the AI step works

1. Staff click **Run AI Analysis**. The backend sends only `scan_id` and the Orthanc study ID to the CDSS service.
2. The service accepts **single-image CR/DX studies only** (decision D12). Multi-slice series (CT, MRI) can be uploaded and viewed, but analyzing them returns `422` "Multi-image studies are not supported in v1".
3. The service downloads an **anonymized** copy from Orthanc (never the original), runs the detector, writes an overlay PNG and returns boxes. The backend stores the result as `pending`.
4. Patients see a result only after a clinician accepts it. Accepting copies the boxes into the study's annotations (`bbox`).

## 2. Start the imaging stack

```bash
cp .env.example .env            # if not done yet; change every CHANGE_ME value
# Set CDSS_SERVICE_KEY to a random value (the service refuses the placeholder):
#   python -c "import secrets; print(secrets.token_urlsafe(48))"
# If you change ORTHANC_PASSWORD, update ORTHANC_BASIC_AUTH too (see .env.example)
docker compose --profile imaging up -d --build
docker compose ps               # orthanc, cdss-service, backend, nginx should be healthy
```

The CDSS service needs `cdss-service/models/model.pt` and `config.json`. Until the trained weights exist (Workstream A), make mock ones:

```bash
cd cdss-service
python scripts/make_mock_model.py --out models   # random weights: always "No fracture detected"
```

To see boxes while there is no trained model, set `CDSS_DETECTOR_BACKEND=stub` in `.env` and run `docker compose up -d cdss-service`. Stub results carry `-stub` in `model_version` and are fake; never use them in the final demo.

## 3. Demo data

| What | Command | Use |
| --- | --- | --- |
| Synthetic knee CT series (40 slices) | `docker compose exec backend python -m scripts.make_demo_dicom --out /tmp/demo_dicom --slices 40` then `docker compose cp backend:/tmp/demo_dicom ./demo_dicom` | Viewer: MPR and 3D |
| Single-image radiographs (DX), MONOCHROME1 variants, invalid files | `cd cdss-service && python scripts/make_demo_dicoms.py --out demo` | AI analysis (`demo/valid/*.dcm`) and its error cases (`demo/invalid/`) |

For realistic images, use public datasets, for example FracAtlas radiographs (CC BY 4.0) wrapped as DICOM with `make_demo_dicoms.py --images ...`. Upload only de-identified data.

## 4. Walkthrough (acceptance checks)

| # | Role | Steps | Expected |
| --- | --- | --- | --- |
| 1 | Staff (`doctor1@hcis.test`) | Patients → Open profile → Upload DICOM → select all files of one study → Upload to PACS | The study appears in the list, and the OHIF viewer opens it. |
| 2 | Staff | Upload a non-DICOM file | `… is not a valid DICOM file.` |
| 3 | Staff | Upload the same study for a different patient | `409` “already registered to another patient” |
| 4 | Staff | Viewer: zoom, pan, window/level, MPR and 3D (OHIF layout menu) | The tools work on the CT series. |
| 5 | Staff | Upload `cdss-service/demo/valid/synthetic_00_mono2.dcm`, then Run AI Analysis | A result appears with status **PENDING**, the boxes over the image (if any), the disclaimer, and Accept/Reject. |
| 6 | Staff | Run AI Analysis on the CT series | `Multi-image studies are not supported in v1…` (D12). Nothing is stored. |
| 7 | Patient (owner) | My Profile → My Imaging Studies | Sees the study; the AI panel says no reviewed result yet. |
| 8 | Staff | Accept | Status changes to **ACCEPTED**; a second review returns `409` and the panel refreshes. |
| 9 | Patient (owner) | Refresh | The accepted result is now visible with its fracture probability. With no boxes the finding is *No fracture detected* and the text says a fracture is not excluded. |
| 10 | Staff | Measurements & Notes → Length 12.5 mm + note → Save | Saved to the patient record; the patient sees it read-only. Accepted AI boxes are listed as "AI box accepted". |
| 11 | Staff | With two studies, click Compare Studies | Two viewers side by side (current vs comparison), for example the CT and the MRI of the same knee. |
| 12 | Staff | Image lab → draw a measurement → *Save annotated image to record* | The image with its drawings appears under *Annotated images in record*; the patient sees it read-only. |
| 12 | Other patient | Open `/api/v1/scans/<id>/viewer-token` of someone else's scan | `403` |
| 13 | Anyone | Open `http://localhost/dicom-web/studies` without a viewer cookie | `403` |
| 14 | Admin | Any `/api/v1/scans…` call | `403` (admins have no image access) |
| 15 | Patient | Signed in on two browsers, reset the password on one | The other browser is signed out at its next action; its viewer stops loading images; only the new password signs in. |

Automated version of steps 5, 7, 8 and 9 against the running stack:

```bash
docker compose cp cdss-service/demo/valid/synthetic_00_mono2.dcm backend:/tmp/ok.dcm
docker compose cp cdss-service/demo/invalid/wrong_modality_ct.dcm backend:/tmp/ct.dcm
docker compose exec backend python -m scripts.cdss_e2e /tmp/ok.dcm --invalid /tmp/ct.dcm
```

## 5. The AI model (F22)

The service runs **OrthoFuzzyNet** (`ortho-fuzzy-v1.0`, `cdss-service/app/fuzzy_model.py`): a PyTorch fuzzy-logic model with fixed parameters in `cdss-service/models/config.json` (smoothing, feature gains, sigmoid memberships, rule weight, `conf_threshold` 0.5, `max_det` 3). There are no weights to train or download. It reports the boxes, the finding and `Fracture probability: NN%` in the report text. See `cdss-service/README.md` for the rules. After changing `config.json`, bump `model_version` and restart the service.

The *Historical ML evaluation* card on the Operations page shows the archived numbers of the earlier YOLOv8s detector and is kept for reference only.

## 6. Automated tests

| Suite | Command | Covers |
| --- | --- | --- |
| Backend unit | `cd backend && pytest tests/f01_f08 tests/unit` | CDSS routes and contract validation, review rules (409), overlay access, reset password (all sessions end), profile, past-date and past-time booking. |
| Backend integration | `pytest tests/integration` (needs `ORTHO_TEST_DATABASE_URL`) | Upload checks, role and ownership rules, the viewer cookie gate, CDSS analyze and review with patient visibility, two simultaneous reviews (only one wins), annotations. Orthanc and the CDSS service are replaced by test doubles. |
| CDSS service | `cd cdss-service && pytest` | Anonymization, preprocessing, box conversion, every error status, DICOM/PNG parity, startup checks. |
| Web app | `cd frontend && npm test` | Imaging panel (viewer, CDSS boxes, accept/run, 409 refresh, null confidence, patient restrictions, compare, measurements, multi-file upload), reset password, time display. |
| EMR client | `cd emr-client && npm test` | FHIR client and time display. |

## 7. Known limits

- **F20 filters:** sharpening, smoothing and noise reduction are in the Image Lab tab (original vs processed), not inside OHIF. Reference definitions are in `docs/f20-references/`.
- **Viewer cross-origin isolation:** when OHIF is embedded in the page, some decoders may run without `SharedArrayBuffer`. Use the viewer's **Full screen** link for heavy 3D work.
- **Reset password** checks the account by email only, as requested for this prototype. A production system must send a one-time link by email. A reset ends every existing session of the account.
- **AI scope:** single-image CR/DX radiographs only (D12).
