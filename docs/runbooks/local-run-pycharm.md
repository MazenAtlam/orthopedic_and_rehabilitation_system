# Local run in PyCharm (no Docker)

Docker remains the reference deployment (`docker compose up`). This guide runs the same
services directly on Windows, which is how the project is opened and demonstrated in PyCharm.

## What runs where

| Service | Command (`scripts/dev/run.py …`) | Port |
| --- | --- | --- |
| PostgreSQL (portable, in `.local/pg-runtime`) | `db` | 55432 |
| Migrations + demo data | `migrate-seed` | — |
| Fill every page with linked demo data (once) | `demo-data` | — |
| Backend API + local viewer gateway | `backend` | 5000 |
| CDSS service (Python rules, CPU) | `cdss` | 5001 |
| EMR HL7 listener + outbox retry | `hl7-listener` | 2576 |
| RIS/LIS HL7 gateway | `hl7-gateway` | 2575 |
| Web app (Vite) | `web` (Vite through node, no npm prompt on Stop) | 5173 |
| EMR client (Vite) | `emr` (Vite through node, no npm prompt on Stop) | 5174 |
| Orthanc for Windows (service) | installed once, see below | 8042, 4242 |

Settings: the launcher reads your `.env` (optional, for example `SMTP_*`) and
`.local/local.env` (random secrets, created on first run). Both are git-ignored.

## First time

1. Python 3.12 virtual environments: `.venv` (backend, tools) and `cdss-service/.venv`
   (PyTorch fuzzy fracture model and DICOM processing). `npm ci` in `frontend/` and `emr-client/`.
2. Orthanc: run the official installer `OrthancInstaller-Win64-<version>.exe` (choose the
   DICOMweb and OHIF plugins). Then copy the settings from `imaging/orthanc/orthanc.json`
   into the service's configuration folder and restart the *Orthanc* service. HTTP stays on
   `127.0.0.1:8042`, DICOM on 4242. User/password must match `ORTHANC_USER/ORTHANC_PASSWORD`.
3. In PyCharm: *File → Open* the repository folder. Set the interpreter to `.venv\Scripts\python.exe`.
4. Run **1. Database (PostgreSQL)**, then **2. Migrate + seed demo data**. Optionally, with the CDSS service running, run **3. Fill every page with linked demo data** once.

## Every day

Run **HCIS: Run all** (compound). It starts the API, CDSS, both HL7 apps, the web app and the
EMR client, each in its own tab. Then run **Health check**: every line should say `OK`.

Open http://localhost:5173 and sign in with a demo account (README section 7). Emails
(verification, password reset) appear under *Dev mailbox* (`/dev/mailbox`) and in
`.local/outbox/`.

## Tests

* **Backend tests (pytest)**: unit and SQLite suites run as is. For the PostgreSQL
  integration suite set `ORTHO_TEST_DATABASE_URL` to an **empty** database (for example
  `hcis_test`); it is created and dropped by the tests' migrations.
* **Frontend tests (Jest)**; CDSS: `cdss-service\.venv\Scripts\python -m pytest`;
  HL7 gateway: `python -m pytest hl7-gateway`; modality simulator:
  `python -m pytest imaging/modality-simulator`.

## Stop

Stop the configurations in PyCharm. The database keeps running until
`.local\pg-runtime\bin\pg_ctl stop -D .local\pgdata`.
