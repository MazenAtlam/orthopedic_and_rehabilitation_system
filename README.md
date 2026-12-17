# Orthopedic and Rehabilitation System

A web-based clinical management system for orthopedic clinics and rehabilitation centers. It manages patient registration, appointments, musculoskeletal electronic medical records (EMR), prescriptions, rehabilitation plans, billing, and reports. In Phase 3, it adds a rules-based Clinical Decision Support System (CDSS) for orthopedic scans and an interactive web DICOM viewer, alongside HL7 FHIR R4 data exchange. The final version (Phase 4) adds HL7 v2.5 messaging over MLLP, a Radiology Information System (orders, worklist, reports), a PACS broker with a DICOM modality simulator, SNOMED CT → ICD-10 coding, a full clinical record (allergies, problems, SOAP notes, encounters, consent), and the bonus features listed in [Final scope](#final-scope-phase-4).

> **Note:** This repository is a university course prototype (Healthcare Information System, Team 03, Faculty of Engineering, Cairo University). It is for educational use only and is not a certified medical product.

[Local submission and demonstration guide](docs/runbooks/local-submission.md)

## Contents

1. [Project description](#1-project-description)
2. [Prerequisites](#2-prerequisites)
3. [Getting started](#3-getting-started)
4. [Run guide](#4-run-guide)
5. [Data schema](#5-data-schema)
6. [APIs](#6-apis)
7. [Demo](#7-demo)
8. [Testing and code style](#8-testing-and-code-style)
9. [License](#9-license)
10. [Acknowledgments](#10-acknowledgments)

Reference documents in [`docs/`](docs):
- [Phase 0 Project Report](docs/design/Phase%200_Description.pdf) — system overview, tools, team, and code style
- [Phase 1 System Design](docs/design/Phase_1_System_Design.pdf) — architecture, ER diagram, data dictionary, APIs, and RBAC
- [Phase 1 Design Addendum: CDSS Fracture Detection](docs/design/Phase_1_Design_Changes_CDSS.md) — historical YOLOv8s design (the shipped model is now the PyTorch fuzzy model `ortho-fuzzy-v1.0`, same result contract), `cdss_result`/`annotation` schema changes, and FracAtlas split notes
- [CDSS screen contract (F24)](docs/cdss-contract/CDSS_Screen_Contract_F24.md) — every screen state with real captured API responses (`docs/cdss-contract/fixtures/`)
- [F20 image enhancement references](docs/f20-references/F20_Image_Enhancement_References.md) — exact filter definitions, window/level presets, reference images and test vectors
- [Phase 2 Runbook](docs/runbooks/phase2-core-system.md) — setup, run instructions, and 70 Normal/Edge test cases
- [Phase 3 Runbook](docs/runbooks/phase3-imaging-cdss.md) — imaging stack (Orthanc, OHIF, viewer gateway), CDSS service, and the demo walkthrough
- [Local run in PyCharm (no Docker)](docs/runbooks/local-run-pycharm.md) — portable PostgreSQL, Orthanc for Windows, run configurations
- [HL7 v2.5, modality simulator and email](docs/runbooks/hl7-dicom-email.md) — MLLP gateway, MWL/C-STORE demo, verification and reset emails
- [Backup and restore](docs/runbooks/backup-restore.md) — database dump plus PACS export, verify and restore
- [Architecture](docs/architecture/architecture.md) and [database ERD](docs/database/erd.md)
- User guides: [admin](docs/user-guides/admin.md), [clinical staff](docs/user-guides/staff.md), [patient](docs/user-guides/patient.md)
- [HCIS theory notes](docs/academic/theory.md) and the [279-item requirements matrix](docs/review/requirements-matrix.csv)

---

## 1. Project description

### Project status

| Phase | Scope | Status |
| --- | --- | --- |
| **Phase 0** | System choice, tools, team roles, repository setup, code style | Done |
| **Phase 1** | Task division, layered architecture, 17-table ER diagram, API and RBAC design | Done |
| **Phase 2** | Healthcare system (auth, users, patients, appointments, EMR, rehab, billing, reports, FHIR R4, EMR client) | Done |
| **Phase 3** | CDSS and DICOM system (Orthanc PACS, OHIF viewer, PyTorch fuzzy fracture model, annotations) | Done — see the [Phase 3 runbook](docs/runbooks/phase3-imaging-cdss.md) |
| **Phase 4** | Final integration: HL7 v2.5, RIS, PACS broker, SNOMED→ICD-10, clinical record, bonuses, user guides | Done — see [Final scope](#final-scope-phase-4) |

### Final scope (Phase 4)

| Area | What was added | Where |
| --- | --- | --- |
| HL7 v2.5 | ADT^A01/A02/A03/A04/A08, ORM^O01, ORU^R01, SIU, QBP^Q21/RSP^K21, ACK; MLLP sender/listener; outbox with retry and replay; message inspector | `backend/app/hl7/`, `hl7-gateway/`, *HL7 Messages* page |
| RIS | Orders with accession numbers, status machine (Requested → Scheduled → Arrived → In progress → Completed → Reported), radiologist worklist, structured report (Indication, Technique, Findings, Impression), sign-off, dashboard and turnaround | *Radiology (RIS)* page |
| PACS broker | Modality Worklist (C-FIND), C-STORE, C-ECHO via a pynetdicom simulator; studies matched to orders by accession number | `imaging/modality-simulator/` |
| Image Lab | Zoom, pan, rotate, window/level presets, MPR (axial/sagittal/coronal), WebGL 3D volume rendering, sharpen/smooth/denoise, distance/angle/area measurements, side-by-side comparison (for example CT vs MRI of the same knee), save the annotated image into the patient record, DICOM QC, bone segmentation with STL export | *DICOM viewer* page |
| Coding | Local SNOMED CT subset (fictional demo release) → WHO ICD-10 map rules, clinician confirmation, pending-coding list, billing hold | *Coding & Data Quality* page |
| Clinical record | MRN, duplicate detection, allergies, problem list, SOAP notes, encounters (outpatient/inpatient ADT), consent, reminders, trends, labs with LOINC and unit normalisation, insurance, FHIR bundle import, record versions | patient chart, *My Record* |
| Accounts | Email verification and password reset with single-use button links (dev mailbox or SMTP) | `backend/app/services/mail.py` |
| Bonuses | Exercise coach with camera pose tracking and a game, adaptive difficulty, adherence; explainable-AI heatmap; model evaluation dashboard; real-time sync (SSE); smart waiting list; what-if scheduler; accessibility mode; hospital simulation; storage consistency check; backup/restore; patient-journey test | *Operations* page, *My Record*, rehab plans |

### User roles

The system uses role-based access control (RBAC) with ownership checks across three roles:

| Role | What the user can do |
| --- | --- |
| **Admin** | Create and manage staff/admin accounts, activate or deactivate users, set service prices, manage invoices and cash/card payments, and view system, patient, and financial reports. Admins cannot read clinical medical notes or scans. |
| **Clinical staff** *(doctor, physiotherapist, radiologist, nurse)* — radiologists also sign reports in the RIS | View and edit patient profiles, manage appointments, write visit records with ICD-10 codes, add prescriptions, create rehabilitation plans and log sessions (pain score and range of motion), issue invoices, view patient reports, and *(Phase 3)* upload DICOM scans, run AI analysis, review findings, and annotate images. |
| **Patient** | Self-register, edit own profile, book and cancel own appointments, view own medical records, prescriptions, and rehabilitation plans, pay own invoices online (simulated), and *(Phase 3)* view own scans and clinician-accepted AI results. |

### Architecture and tech stack

Browser traffic enters through a single Nginx reverse proxy, which routes UI requests to the React web application and API calls to the Flask backend. A standalone EMR client connects only through the HL7 FHIR R4 endpoints to prove standard healthcare interoperability.

| Layer | Technology | Purpose |
| --- | --- | --- |
| **Web application** | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Recharts | Clinic portal and dashboards for admin, clinical staff, and patients |
| **EMR client** | React 18, Vite, Fetch (HL7 FHIR R4 JSON) | Separate FHIR-only client for reading patient records and appointments |
| **Reverse proxy** | Nginx 1.27 | Single entry point on port `80`, routing, and request rate limiting |
| **Backend API** | Python 3.12, Flask, SQLAlchemy ORM, Alembic, Flask-JWT-Extended, bcrypt | Business rules, JWT authentication, RBAC, audit logging, and FHIR R4 mapping |
| **Database** | PostgreSQL 16 (`btree_gist`) | Stores users, clinical records, schedules, billing, and append-only audit logs |
| **Terminology & standards** | HL7 v2.5 (MLLP), HL7 FHIR R4, DICOM (DIMSE + DICOMweb), WHO ICD-10, LOINC, SNOMED CT (demo subset) | Messaging, clinical data exchange and coding |
| **DICOM & AI** | Orthanc (PACS / DICOMweb), OHIF Viewer, pydicom, pynetdicom, NumPy, WebGL2, Python image rules, MediaPipe Pose (browser) | DICOM storage, MPR/3D viewing, segmentation, radiograph review prompts, exercise tracking |
| **DevOps & testing** | Docker Compose, GitHub Actions, Pytest, Jest | Containerized setup, CI checks, and V-Model automated testing |

### Repository structure

```text
.
├── .github/
│   ├── workflows/ci.yml          # CI pipeline: style checks, unit/integration tests, Docker smoke test
│   └── pull_request_template.md
├── backend/                      # Flask REST API, FHIR R4 module, Alembic migrations, tests
│   ├── app/                      # api/v1, auth, fhir, models, schemas, services, utils
│   ├── migrations/               # Alembic database revisions 0001-0011
│   ├── scripts/                  # seed, ICD-10 loader, demo DICOM, backup, hospital simulation, HL7 listener
│   └── tests/                    # unit, f01_f08, and PostgreSQL integration suites
├── frontend/                     # React + TypeScript clinic web application
├── emr-client/                   # Standalone React HL7 FHIR R4 client
├── cdss-service/                 # CDSS service (PyTorch fuzzy fracture model and heatmaps)
├── hl7-gateway/                  # Separate RIS/LIS receiving application (HL7 v2.5 over MLLP)
├── imaging/
│   ├── orthanc/orthanc.json      # Orthanc DICOMweb + OHIF plugin settings
│   └── modality-simulator/       # pynetdicom modality: MWL, C-STORE, C-ECHO, C-FIND
├── deployment/vercel/            # Hosted demo build
├── nginx/default.conf.template   # Reverse proxy, rate limits, and the OHIF/DICOMweb viewer gate
├── database/seed/                # WHO ICD-10 loader guide and local archive cache
├── docs/                         # design, architecture, database, runbooks, user-guides, academic, review, reports
├── .run/                         # PyCharm run configurations (local run without Docker)
├── scripts/dev/                  # start-local.ps1
├── docker-compose.yml
├── .env.example
├── LICENSE
└── README.md
```

---

## 2. Prerequisites

### Required software

| Tool | Needed for | Check command |
| --- | --- | --- |
| **Git** | Cloning the repository | `git --version` |
| **Docker Desktop** (Windows/macOS) or **Docker Engine** (Linux) | Running containers | `docker --version` |
| **Docker Compose v2** (`docker compose` with a space) | Starting and stopping the stack | `docker compose version` |
| **Web browser** (Chrome, Edge, or Firefox) | Opening the web app and EMR client | — |
| **`curl`** *(optional)* | Testing API endpoints from the terminal | `curl --version` |

> Optional (only if running tools outside Docker): **Python 3.12**, **Node.js 20**, and **PostgreSQL 16**.

### Machine requirements

- Internet access on the first build to download Docker images, packages, and the WHO ICD-10 archive (if not already cached in `database/seed/`).
- At least 4 GB of free disk space for Docker images and the PostgreSQL volume.
- These five local ports must be free: **`80`** (Nginx), **`5000`** (Backend), **`5173`** (Frontend), **`5174`** (EMR client), and **`5432`** (PostgreSQL).
- No external cloud accounts or paid API keys are needed.

---

## 3. Getting started

### Step 1. Clone the repository

```bash
git clone https://github.com/MazenAtlam/orthopedic_and_rehabilitation_system.git
cd orthopedic_and_rehabilitation_system
git checkout develop
```

### Step 2. Create the `.env` file

```bash
# Linux / macOS / Git Bash
cp .env.example .env

# Windows PowerShell
Copy-Item .env.example .env
```

### Step 3. Set secrets in `.env`

Open `.env` and replace the placeholder values for `POSTGRES_PASSWORD`, `SECRET_KEY`, and `JWT_SECRET_KEY`. You can generate strong random keys with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Important notes for `.env`:
- Put the exact same database password in `DATABASE_URL` (used only when running Flask outside Docker).
- Avoid `@`, `:`, `/`, and `#` in `POSTGRES_PASSWORD`.
- Keep `APP_ENV=development`, `DEMO_MODE=1`, and `SEED_ON_START=true` to load the demo accounts and sample clinic data automatically.
- Keep `LOAD_ICD10_ON_START=true` to load the ICD-10 catalog on startup: the 10-code labelled demo set, or all **679** WHO orthopedic codes once the WHO archive is supplied (see [`database/seed/README.md`](database/seed/README.md)).

### Step 4. Build and start the system

```bash
docker compose up -d --build
```

On first startup, the backend automatically:
1. Runs database migrations (`alembic upgrade head`).
2. Loads the ICD-10 catalog (`python -m scripts.load_icd10 --ensure`): the demo set, or the 679 WHO orthopedic codes when the WHO archive is present.
3. Seeds the demo users, appointments, records, rehab plan, services, and invoices (`python -m scripts.seed`).

### Step 5. Verify all services are healthy

```bash
docker compose ps
```

All five services (`db`, `backend`, `frontend`, `emr-client`, `nginx`) should show `running` and `healthy`:

| Check | URL | Expected result |
| --- | --- | --- |
| API health (via Nginx) | http://localhost/api/v1/health | `{"status":"ok"}` |
| Clinic web application | http://localhost | Login page (`OrthoRehab HIS`) |
| Standalone EMR client | http://localhost:5174 | `EMR client` — `Connect to patient records` |

---

## 4. Run guide

### Service URLs

| Service | Address | Notes |
| --- | --- | --- |
| **Web application (recommended)** | http://localhost | Served through Nginx |
| **REST & FHIR API base** | http://localhost/api/v1 | Proxied to Flask with rate limiting (`20 req/s`, burst `40`) |
| **Standalone EMR client** | http://localhost:5174 | Connects to `/api/v1/fhir` using a Bearer access token |
| **Backend direct port** | http://localhost:5000/api/v1/health | Direct Flask container port |
| **PostgreSQL** | `localhost:5432` | User, password, and database name from `.env` |

### Sidebar navigation by role

| Sidebar page | Admin | Clinical staff | Patient |
| --- | :-: | :-: | :-: |
| Dashboard & Reports | Yes | Yes | Yes |
| User Management | Yes | No | No |
| Operations (waiting list, what-if, AI evaluation, storage check) | Yes | Yes | No |
| Access Log | Yes | No | No |
| Appointments | Yes | Yes | Yes |
| Patients (chart, clinical record) | No | Yes | No |
| My Health Record (record, exercise coach) | No | No | Yes |
| Musculoskeletal EMR | No | Yes | Yes |
| Rehab & Physio Plans | No | Yes | Yes |
| Orthanc DICOM & CDSS (Image Lab, AI) | No | Yes | Yes |
| RIS Worklist & Orders | No | Yes | No |
| Coding & Data Quality | Yes | Yes | No |
| Billing & ICD-10 | Yes | Yes | Yes |
| HL7 Interface | Yes | Yes | No |
| My Profile | Yes | Yes | Yes |

Opening a protected route without signing in redirects to `/login`. Opening a route outside your role redirects to `/dashboard`.

### Connecting the standalone EMR client

The EMR client on http://localhost:5174 represents an external clinical viewer that speaks only HL7 FHIR R4. Generate a short-lived demo access token from the running backend:

```bash
# Staff token (views all patients and all 5 tabs: Appointments, Visit history, Prescriptions, Rehabilitation, Imaging)
docker compose exec backend python -m flask --app wsgi demo-fhir-token --role staff

# Patient token (views only that patient's own profile and tabs)
docker compose exec backend python -m flask --app wsgi demo-fhir-token --role patient
```

Copy the printed token, open http://localhost:5174, paste it into **Access token**, and click **Connect**. *(Note: an `--role admin` token shows only the **Appointments** tab because admins are blocked from reading clinical FHIR resources.)*

### Common Docker and database commands

| Task | Command |
| --- | --- |
| Check container status | `docker compose ps` |
| Follow backend logs | `docker compose logs -f backend` |
| Stop services and **keep** database data | `docker compose down` |
| Stop services and **wipe** database volume (clean reset) | `docker compose down -v` |
| Apply changes made to `.env` | `docker compose up -d --force-recreate` |
| Restart backend (clears in-memory failed-login locks) | `docker compose restart backend` |
| Open PostgreSQL interactive shell | `docker compose exec db psql -U hcis_user -d hcis_db` |
| Re-run demo seed manually | `docker compose exec backend python -m scripts.seed` |
| Start Phase 3 imaging (Orthanc + OHIF + CDSS) | `docker compose --profile imaging up -d --build` |
| Make a synthetic knee CT series to upload | `docker compose exec backend python -m scripts.make_demo_dicom --out /tmp/demo_dicom` (then `docker compose cp backend:/tmp/demo_dicom ./demo_dicom`) |

### Troubleshooting

| Issue | Solution |
| --- | --- |
| `Copy .env.example to .env first` | Run `cp .env.example .env` (or `Copy-Item .env.example .env` in PowerShell). |
| Port `80` or `5432` already in use | Stop the conflicting local program or change the host port in `docker-compose.yml` / `.env`. |
| Windows `\r` line-ending error in `entrypoint.sh` | Run `git add --renormalize .` and rebuild with `docker compose build backend`. |
| Hot reload does not trigger on Windows | Ensure `CHOKIDAR_USEPOLLING=true` in `.env`. |
| `demo-fhir-token` says `DEMO_MODE=1` is required | Set `DEMO_MODE=1` and `APP_ENV=development` in `.env`, then run `docker compose up -d --force-recreate backend`. |
| `401` response on API calls | Access tokens expire after 15 minutes; sign in again or call `/api/v1/auth/refresh`. |

---

## 5. Data schema

The PostgreSQL database contains **41 application tables** (plus `alembic_version`), created by Alembic migrations `0001`–`0013`. The full ERD and data dictionary are in [docs/database/erd.md](docs/database/erd.md). The original 17-table design, with full column types and rules, is in [Phase 1 System Design (Table 3)](docs/design/Phase_1_System_Design.pdf).

### Database rules

- **Naming:** lowercase `snake_case` with singular table names. (`"user"` is quoted in raw SQL because `user` is a reserved word in PostgreSQL.)
- **Keys & timestamps:** integer primary keys (`icd10_code` uses `code` as its primary key); all timestamps are stored in **UTC**.
- **No accidental deletes:** every foreign key uses `ON DELETE RESTRICT`. Accounts are deactivated (`is_active = false`) and appointments/invoices are marked `cancelled` rather than deleted.
- **No double booking:** a PostgreSQL `btree_gist` exclusion constraint (`appointment_staff_no_overlap`) blocks overlapping `booked` slots `[start_time, end_time)` for the same staff member, even in raw SQL.
- **Immutable audit log:** database triggers block `UPDATE`, `DELETE`, and `TRUNCATE` on `audit_log`. Clinical text is never written to `audit_log`.
- **DICOM separation:** raw DICOM files are stored in Orthanc (Phase 3); the `scan` table stores only `study_uid` and `orthanc_id`.
- **CDSS fracture detections & copy-on-accept annotations:** `cdss_result` stores normalized bounding boxes in `detections` (`JSONB` array), optional source `image_width` / `image_height`, and `confidence` as the maximum box confidence (`NULL` when no boxes are detected). AI boxes are never inserted directly into `annotation`; accepting a result copies each box into `annotation` with `type = 'bbox'` and `created_by` set to the reviewing clinician.

### Entity-relationship diagram

```mermaid
erDiagram
    user ||--o| patient : "has profile"
    user ||--o| staff : "has profile"
    user ||--o{ audit_log : "creates"
    patient ||--o{ appointment : "books"
    staff ||--o{ appointment : "attends"
    patient ||--o{ medical_record : "has"
    staff ||--o{ medical_record : "writes"
    icd10_code ||--o{ medical_record : "codes"
    medical_record ||--o{ prescription : "includes"
    patient ||--o{ treatment_plan : "follows"
    staff ||--o{ treatment_plan : "creates"
    treatment_plan ||--o{ rehab_session : "includes"
    appointment |o--o| rehab_session : "linked to"
    patient ||--o{ scan : "owns"
    medical_record |o--o{ scan : "linked to"
    staff ||--o{ scan : "uploads"
    scan ||--o{ cdss_result : "analyzed by"
    staff |o--o{ cdss_result : "reviews"
    scan ||--o{ annotation : "has"
    staff ||--o{ annotation : "creates"
    patient ||--o{ invoice : "billed"
    appointment |o--o{ invoice : "billed in"
    icd10_code |o--o{ invoice : "coded by"
    invoice ||--|{ invoice_item : "contains"
    service ||--o{ invoice_item : "refers to"
    invoice ||--o{ payment : "paid by"
```

### Database-to-FHIR R4 mapping

| Database table(s) | HL7 FHIR R4 resource(s) | Mapped content |
| --- | --- | --- |
| `patient` | `Patient` | Demographics, birth date, gender, contact details |
| `staff` | `Practitioner` | Doctors, physiotherapists, radiologists, nurses |
| `appointment` | `Appointment` | Start/end UTC time, appointment type, status, participants |
| `medical_record` | `Encounter`, `Condition` | Clinical visit and ICD-10 coded diagnosis |
| `prescription` | `MedicationRequest` | Medication name, dose, frequency, duration, instructions |
| `treatment_plan` | `CarePlan` | Rehabilitation title, goal, period, status |
| `rehab_session` | `Procedure`, `Observation` | Completed therapy session, pain score (`0–10`), range of motion (`deg`) |
| `scan` | `ImagingStudy` | DICOM Study UID (`urn:dicom:uid`), modality, body part, study date |
| `cdss_result` | `DiagnosticReport` | AI finding, conclusion text, and clinician review status (`pending` → `preliminary`, `accepted` → `final`, `rejected` → `entered-in-error`; patients see `accepted`/`final` only; bounding boxes are omitted from FHIR) |
| `invoice`, `invoice_item` | `Invoice` | Line-item price snapshots, total amount, billing status |
| `payment` | `PaymentNotice` | Payment amount, method, status, timestamp |

---

## 6. APIs

All endpoints live under **`/api/v1`**. Role legend: **`A`** = Admin, **`S`** = Clinical staff, **`P`** = Patient, **`P (own)`** = Patient accessing only their own records.

### General API conventions

- **Authentication:** send `Authorization: Bearer <access_token>` on all endpoints except `/auth/register`, `/auth/login`, `/auth/refresh` (uses the `HttpOnly` `refresh_token_cookie`), and `/health`.
- **Pagination:** list endpoints accept `?page=` and `?page_size=` (returning `{"items": [...], "page", "page_size", "total"}`) or return a JSON array when unpaged.
- **Money & dates:** currency values are decimal strings in **EGP** (for example `"300.00"`). Dates use `YYYY-MM-DD`; timestamps use ISO-8601 UTC.
- **Error format:** REST errors return `{"error": {"code": "...", "message": "...", "details": [...]}}` with status codes `400`, `401`, `403`, `404`, `409`, `422`, `429`, `502` (CDSS service down or timed out), or `503` (Orthanc unavailable during upload). FHIR endpoints return `application/fhir+json` `OperationOutcome` resources.
- **Time rule:** the API stores, compares and returns every timestamp in UTC (`...Z`). The web app and the EMR client convert instants to the browser's own time zone, detected automatically, only when displaying them, and show the zone name (for example `10:00 AM GMT+2`). Calendar dates (birth date, study date, the clinic date picker) are UTC dates and are never shifted.

### Phase 2 REST endpoints (`/api/v1`)

| Group | Method & path | Description | Roles |
| --- | --- | --- | --- |
| **Health** | `GET /health` | Service health check (`{"status": "ok"}`) | Public |
| **Auth** | `POST /auth/register` | Register a new patient user and patient profile | Public |
| | `POST /auth/login` | Sign in; returns `access_token` + sets `HttpOnly` refresh cookie | Public |
| | `POST /auth/reset-password` | Set a new password from `email`, `new_password`, `confirm_password` (prototype: verified by email only; unknown emails count toward a per-IP lock). Every existing session of the account ends immediately: old access, refresh and viewer tokens are rejected, and only the new password signs in | Public |
| | `GET /profile` | Read the signed-in account with its patient or staff profile | A, S, P |
| | `PUT /profile` | Edit own profile (patients: demographics; staff: name, phone, specialty; email change needs `current_password`) | A, S, P |
| | `POST /auth/refresh` | Issue a new access token from the refresh cookie | A, S, P |
| | `POST /auth/logout` | Revoke current access/refresh tokens and clear cookie | A, S, P |
| **Users & profiles** | `GET /users` | List user accounts (filterable by `role`, `is_active`, `q`) | A |
| | `POST /users` | Create a staff or admin account | A |
| | `PATCH /users/:id` | Update role or activate/deactivate an account | A |
| | `GET /patients` | Search and list patients | A, S |
| | `GET /patients/:id` | Read a patient profile | A, S, P (own) |
| | `PUT /patients/:id` | Update a patient profile | A, S, P (own) |
| | `GET /staff` | List clinical staff (used when booking appointments) | A, S, P |
| **Appointments** | `GET /staff/:id/availability` | List free 30-minute UTC slots for `?date=YYYY-MM-DD` | A, S, P |
| | `GET /appointments` | List appointments (filter by `patient_id`, `staff_id`, `date`, `status`) | A, S, P (own) |
| | `POST /appointments` | Book an appointment (enforces overlap check; a start before today (UTC) or a time that has already passed returns `422`) | A, S, P (own) |
| | `PATCH /appointments/:id` | Reschedule or update appointment status | A, S, P (own) |
| | `DELETE /appointments/:id` | Cancel an appointment (`status = cancelled`) | A, S, P (own) |
| **EMR & Rx** | `GET /patients/:id/records` | List a patient's medical visit history | S, P (own) |
| | `POST /records` | Create a visit record with diagnosis and ICD-10 code | S |
| | `GET /records/:id` | Read a single visit record | S, P (own) |
| | `PUT /records/:id` | Update a visit record | S |
| | `POST /records/:id/prescriptions` | Add a prescription to a visit record | S |
| | `GET /patients/:id/prescriptions` | List prescriptions for a patient | S, P (own) |
| **Rehabilitation** | `GET /treatment-plans` | List rehabilitation treatment plans | S, P (own) |
| | `POST /treatment-plans` | Create a rehabilitation treatment plan | S |
| | `PATCH /treatment-plans/:id` | Update plan goal, end date, or status | S |
| | `GET /treatment-plans/:id/sessions` | List logged rehab sessions for a plan | S, P (own) |
| | `POST /treatment-plans/:id/sessions` | Log a session (`pain_score` `0–10`, `range_of_motion`) | S |
| **Billing & ICD-10** | `GET /icd10?q=` | Search the ICD-10 catalog by code or keyword | A, S |
| | `GET /services` | List active clinic services and EGP prices | A, S, P |
| | `POST /services` | Create or update a service price (`service_id` optional) | A |
| | `GET /invoices` | List invoices (filter by `patient_id`, `status`) | A, S, P (own) |
| | `GET /invoices/:id` | Read invoice line items, payments, and remaining balance | A, S, P (own) |
| | `POST /invoices` | Create an invoice (unit prices snapshotted from `service`) | A, S |
| | `POST /invoices/:id/payments` | Pay an invoice (`Idempotency-Key` supported; patient uses `online`) | A, P (own) |
| **Reports** | `GET /reports/system` | Daily appointments, logins, and status counts (`?start=&end=`) | A |
| | `GET /reports/patients` | Patient visit totals and top ICD-10 diagnoses (`?start=&end=`) | A, S |
| | `GET /reports/financial` | Collected EGP revenue, open invoices, and outstanding balance | A |

### HL7 FHIR R4 endpoints (`/api/v1/fhir`)

Send `Accept: application/fhir+json` (and `Content-Type: application/fhir+json` on writes):

| Method & path | Description | Roles |
| --- | --- | --- |
| `GET /fhir/metadata` | FHIR R4 `CapabilityStatement` tailored to the caller's role | A, S |
| `GET /fhir/:ResourceType` | Search `Bundle` (`_id`, `_count`, `_page`, `patient` / `subject`) | A, S, P (own) |
| `GET /fhir/:ResourceType/:id` | Read one mapped FHIR resource (`13` supported resource types) | A, S, P (own) |
| `POST /fhir/:ResourceType` | Create `Appointment`, `Encounter`, `MedicationRequest`, `CarePlan`, `Procedure`, or `Observation` | S |

### Phase 3 imaging & CDSS endpoints (`/api/v1`)

Status: **implemented and tested** (F16 upload, F21 viewer, B2 notes, F23 CDSS routes).

| Method & path | Description | Roles |
| --- | --- | --- |
| `POST /scans/:id/analyze` | Run CDSS fracture detection on a scan and store a `pending` result (`201`; `403`; `404` unknown scan or study missing in Orthanc; `422` file rejected by the service or invalid service reply, nothing stored; `502` service down, timed out or misconfigured) | S |
| `GET /scans/:id/cdss-result` | Latest result for the scan. Staff: latest of any status. Patient: latest `accepted` result of their own scan; `404` for pending, rejected, foreign or none (D13) | S, P (own) |
| `PATCH /cdss-results/:id/review` | `{"review_status": "accepted" \| "rejected"}`. `reviewed_by` comes from the JWT; a `reviewed_by` in the body is refused with `422`. Only a `pending` result can be reviewed: any second review is `409` (conditional update, safe under concurrency). Accepting copies boxes to `annotation` | S |
| `GET /cdss-results/:id/overlay` | Overlay PNG written by the CDSS service (`image/png`, `Cache-Control: no-store`); same visibility rule as `cdss-result`; `404` if the file is missing (the UI can redraw from `detections`). This is the `overlay_url` returned with every result | S, P (own, accepted) |
| `GET /cdss-results/:id/image?overlay=0\|1` | Orthanc instance preview (`overlay=0`) or the same overlay PNG (`overlay=1`); used by the React viewer | S, P (own, accepted) |
| `POST /scans` | Upload one study (`multipart/form-data`: one or more `file`, `patient_id`, optional `record_id`). Files are checked with PyDICOM, stored in Orthanc, and the study is registered. Uploading more slices of a registered study adds them. | S |
| `GET /scans?patient_id=` | List a patient's studies | S, P (own) |
| `GET /scans/:id/viewer-token` | Set a 10-minute HttpOnly viewer cookie for that study and return `ohif_url` | S, P (own) |
| `GET /scans/:id/annotations` | Saved measurements and notes | S, P (own) |
| `POST /scans/:id/annotations` | Save a note, length, angle, or arrow (`type`, `data`, `note`) | S |
| `GET /scans/:id/key-images` | Annotated images saved into the patient record for this study | S, P (own) |
| `POST /scans/:id/key-images` | Save an annotated image from the Image Lab (`image` PNG data URL up to 8 MB, optional `title`, `note`); linked to the study's medical record | S |
| `GET /key-images/:id/image` | The saved PNG (audited) | S, P (own) |
| `DELETE /key-images/:id` | Remove an image you saved | S (author) |

#### CDSS service contract & normalized box coordinate convention

`POST /scans/:id/analyze` forwards `{"scan_id", "orthanc_id"}` to the CDSS service (`POST {CDSS_URL}/internal/analyze` with header `X-Service-Key: $CDSS_SERVICE_KEY`, timeout `CDSS_TIMEOUT` = 60 s). The service is on the internal Docker network only (see `cdss-service/README.md`) and returns:

```json
{
  "scan_id": 12,
  "model_version": "ortho-fuzzy-v1.0",
  "finding": "Possible fracture (2 regions)",
  "confidence": 0.87,
  "detections": [
    {"label": "fracture", "confidence": 0.87, "x": 0.41, "y": 0.52, "w": 0.12, "h": 0.09},
    {"label": "fracture", "confidence": 0.55, "x": 0.60, "y": 0.30, "w": 0.08, "h": 0.07}
  ],
  "image_width": 1600,
  "image_height": 1200,
  "report_text": "AI-assisted result, requires clinician review. Possible fracture in 2 regions. Fracture probability: 87%. ..."
}
```

- **Normalized bounding-box coordinates (`0` to `1`):** in every detection object (and copied `bbox` annotation), `x` and `y` are the **top-left corner** of the box and `w` and `h` are its **width and height**, all expressed as fractions of the image width and height. The origin `(0, 0)` is the top-left corner of the image with `y` pointing downward (`0 <= x <= 1`, `0 <= y <= 1`, `0 < w <= 1`, `0 < h <= 1`, `x + w <= 1`, `y + h <= 1`). Pixel coordinates at any display or source size `(W, H)` are `(x * W, y * H, w * W, h * H)`.
- **The model (`ortho-fuzzy-v1.0`):** `cdss-service/app/fuzzy_model.py` is a PyTorch `nn.Module` (CPU) with fixed, documented parameters in `cdss-service/models/config.json`; it has no trained weights. It smooths the image, measures four features per tile (a dark cortical gap between brighter bone, edge strength, trabecular irregularity, bone coverage), turns each into a 0–1 fuzzy membership, and combines them with two fuzzy rules (`gap AND edge AND bone`, `0.8 x (texture AND gap AND bone)`). The strongest tiles above the threshold (0.5) become the boxes, and the report adds `Fracture probability: NN%` plus the rule inputs at the strongest region. It accepts CR/DX/DR/RG radiographs and CT/MR studies; for a CT or MR series the middle slice is analysed. On the 12 FracAtlas demo images it labels 11 correctly. It is a decision aid, not a diagnostic device.
- **Finding and confidence states (two states only):**
  - `N >= 1` detections above the service's `config.json` confidence threshold: `finding` must be `"Possible fracture (1 region)"` or `"Possible fracture (N regions)"` and `confidence` must equal the maximum detection confidence.
  - `0` detections: `finding` must be `"No fracture detected"`, `confidence` must be `null`, and the default report line is `"No fracture detected by AI. This does not exclude a fracture."`
  - Unreadable or unsupported scans return HTTP `422` from the CDSS service and do not create a `cdss_result` row; the backend passes the service's message through with `422`. Service down, timed out, misconfigured (wrong `CDSS_SERVICE_KEY` → service `401`) or malformed replies return HTTP `502`. A reply whose `scan_id` differs from the requested scan is refused with `422`. There is no `"Inconclusive"` state.
- **Clinician review & copy-on-accept:** `reviewed_by` is always taken from the clinician's JWT. Accepting a result atomically copies each box into `annotation` with `type = "bbox"`, `created_by = reviewed_by`, and normalized box metadata (`source = "cdss"`, `result_id`, `model_version`). Rejecting copies nothing.
- **Overlay image naming & access:** any `overlay_path` field returned by the CDSS service is ignored and not persisted. `GET /cdss-results/:id/image?overlay=1` rebuilds the filename from the stored row as `{scan_id}_{model_version}.png` inside `CDSS_OVERLAY_DIR` (bump `model_version` whenever weights or thresholds change). Images are never served as static files and apply the same ownership/acceptance rules as `GET /scans/:id/cdss-result`.
- **FHIR boundary:** HL7 FHIR R4 `DiagnosticReport` exposes the review status and conclusion text only; bounding-box coordinates are not included in FHIR responses.

### Viewer gateway (F21)

Orthanc is not published to the host. The browser reaches OHIF (`/ohif/`) and DICOMweb (`/dicom-web/`) only through Nginx. Nginx asks the backend (`auth_request`) before every request, and the backend allows only the study UIDs in the caller's valid viewer cookies. Admins cannot see images (RBAC matrix, Table 5). Setup, model training, and the demo walkthrough are in the [Phase 3 runbook](docs/runbooks/phase3-imaging-cdss.md).

---

## 7. Demo

### Demo accounts

When `DEMO_MODE=1` and `SEED_ON_START=true`, seven fictional accounts are created. All seven accounts use the password **`Test@12345`** (stored as bcrypt hashes):

| Email | Role | Preloaded demo data |
| --- | --- | --- |
| `admin@hcis.test` | Admin | Full access to user management, service pricing, billing, and all reports |
| `doctor1@hcis.test` | Clinical staff (`doctor`) | Booked consultation with `patient1` tomorrow from `10:00` to `10:30` UTC |
| `physio1@hcis.test` | Clinical staff (`physiotherapist`) | Separate clinician account for therapy and rehabilitation plans |
| `patient1@hcis.test` | Patient | Completed visit (`M25.5`), active rehab plan, and one unpaid invoice (`500.00 EGP`) |
| `patient2@hcis.test` | Patient | Separate visit (`M54.5`) and partially paid invoice (useful for ownership checks) |
| `patient3@hcis.test` | Patient | Clean patient account reserved for 5-attempt lockout and deactivation testing |
| `radiologist1@hcis.test` | Clinical staff (`radiologist`) | Reads the RIS worklist and signs final radiology reports |

### Filling every page with linked demo data

The small seed above leaves many screens empty. To see every dashboard, chart and list filled, run once (after migrate + seed, with the CDSS service running so the demo X-rays get a result):

```bash
python scripts/dev/run.py demo-data        # PyCharm: "3. Fill every page with linked demo data"
```

It drives the real API (about 390 calls), so everything is linked the way a user would create it. It adds 4 staff (`dr.hassan@`, `dr.mariam@`, `physio.omar@`, `nurse.heba@hcis.test`) and 8 patients (`mahmoud.fawzy@`, `yasmin.hamdy@`, `ibrahim.nasser@`, `dina.samy@`, `hossam.kamal@`, `rana.tarek@`, `sherif.mostafa@`, `aya.magdy@hcis.test`), all with the password `Test@12345`. Over the last month each patient has a booked and completed visit, notes, allergies, a diagnosis (half still waiting for coding, so their invoices are on hold), a lab result, an imaging order (some reported, some on the smart waiting list), a rehab plan with sessions and home-exercise sets, insurance, an invoice and payments. It also adds stock items (some low), a real-code terminology release, an inpatient stay with a transfer, HL7 traffic, and a likely duplicate patient (`Mahmoud Fawzi`). Running it again does nothing. Every page also has a **How to use this page** box with plain-language steps.

The same command then adds the **imaging studies** (`backend/scripts/demo_imaging.py`, also `flask demo-imaging`): 15 real X-ray, CT and MRI studies (FracAtlas radiographs and orthopaedic CT/MRI images from Wikimedia Commons, credited in `cdss-service/demo/commons/SOURCES.md`) for the demo patients and six more (`hany.abdelaziz@`, `walid.sabry@`, `mariam.fouad@`, `nadia.kamel@`, `laila.hassan@`, `omar.gamal@hcis.test`). Each study is linked to a visit, an order with its accession number and a signed report; the AI result (different findings and fracture probabilities) is accepted, rejected or left pending, and several studies carry measurements and an annotated image saved to the record. The studies span May to December 2026, so CT vs MRI comparison and the patient timeline have real data. Existing studies are skipped, so it is safe to run again.

### Preloaded service catalog and ICD-10 codes

| Service | Price (EGP) |
| --- | ---: |
| Consultation | 300.00 |
| Physio session | 250.00 |
| X-ray imaging | 400.00 |

- **ICD-10 catalog:** without the WHO archive the seed loads a small labelled demo set (10 codes, for example `M25.5`, `M54.5`, `M17.9`). Importing the free WHO ICD-10 2019 English release adds all `679` musculoskeletal (`M00–M99`) and fracture/dislocation (`S12/S13`–`S92/S93`) codes; see [`database/seed/README.md`](database/seed/README.md).

### Main screens

Screenshots are stored in [`docs/screenshots/`](docs/screenshots):

1. **Login & Registration (`docs/screenshots/01-login.png`)** — Email/password sign-in and self-service patient registration (`/login`, `/register`).
2. **Patient Dashboard (`docs/screenshots/02-patient-dashboard.png`)** — Upcoming appointments, active rehab plans, and unpaid balance for `patient1@hcis.test`.
3. **Appointment Scheduling (`docs/screenshots/03-appointment-booking.png`)** — Clinician picker, dynamic 30-minute free-slot lookup, booking, and overlap conflict handling.
4. **Musculoskeletal EMR & Prescriptions (`docs/screenshots/04-visit-record-icd10.png`)** — Visit notes with affected area, live ICD-10 search, diagnosis, and medication prescriptions.
5. **Rehabilitation Plans & Sessions (`docs/screenshots/05-rehab-plan-sessions.png`)** — Physiotherapy goals and session tracking with pain score (`0–10`) and range of motion (degrees).
6. **Billing & Simulated Payment (`docs/screenshots/06-invoice-payment.png`)** — Itemized EGP invoices with catalog price snapshots and idempotent online/cash payments.
7. **Admin Analytics Dashboard (`docs/screenshots/07-admin-reports.png`)** — Date-filtered KPIs, daily appointment load chart, collected revenue, and top ICD-10 diagnoses.
8. **FHIR EMR Client (`docs/screenshots/08-emr-client-fhir.png`)** — Standalone HL7 FHIR R4 viewer displaying patient demographics, appointments, visits, prescriptions, rehab, and imaging reports.

---

## 8. Testing and code style

### V-Model testing strategy

Each design phase is paired with a verification level:
1. **Unit testing (`Pytest`, `Jest`)** — isolated validators, slot math, billing totals, UI components, and FHIR client helpers.
2. **Integration testing (`Pytest` + PostgreSQL)** — Alembic migrations, `ON DELETE RESTRICT` & `btree_gist` database constraints, append-only `audit_log` triggers, concurrent payment locking, RBAC, and FHIR R4 read/write round-trips.
3. **System testing (70 Runbook test cases)** — end-to-end browser, API, Nginx rate-limit, and database verification (`TC-01` to `TC-70`, 19 Normal + 51 Edge) in [`docs/runbooks/phase2-core-system.md`](docs/runbooks/phase2-core-system.md).
4. **Acceptance testing** — full clinical and patient workflow demonstration.

### Running automated checks and tests

With the Docker stack running:

```bash
# Backend formatting, linting, static types, and fast unit/API tests
docker compose exec backend black --check .
docker compose exec backend flake8 .
docker compose exec backend mypy app
docker compose exec backend pytest

# Frontend formatting, linting, Jest tests, and build
docker compose exec frontend npm run format:check
docker compose exec frontend npm run lint
docker compose exec frontend npm test

# EMR client formatting, Jest tests, and build
docker compose exec emr-client npm run format:check
docker compose exec emr-client npm test
```

> To run the PostgreSQL-backed integration tests inside `backend/tests/integration/`, point `ORTHO_TEST_DATABASE_URL` at a separate **empty** PostgreSQL database (never the live `hcis_db` demo database). See [`backend/README.md`](backend/README.md) for details.

### Code style and Git workflow

- **Python (`backend/`, `cdss-service/`):** PEP 8 enforced with `black`, `flake8`, and `mypy` type annotations.
- **React (`frontend/`, `emr-client/`):** functional components with React Hooks, formatted with `Prettier` and linted with `ESLint`.
- **PostgreSQL:** lowercase `snake_case` names, singular table nouns, and uppercase SQL keywords (`SELECT`, `FROM`, `WHERE`).
- **Git & CI:** branches follow `main` (stable), `develop` (integration), and `feature/<ID>-<topic>`. Commits use Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`). Every pull request runs [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and requires peer review before merging.

---

## 9. License

This project is licensed under the **MIT License** — see the [`LICENSE`](LICENSE) file for full details.

- **Patient data:** all accounts, names, visits, and scans in this repository are strictly fictional.
- **ICD-10 terminology:** ICD-10 codes and titles belong to the World Health Organization (WHO); see [`database/seed/README.md`](database/seed/README.md) for WHO ICD-10 licensing guidance.

---

## 10. Acknowledgments

### Team 03 — Systems and Biomedical Engineering, Cairo University

| # | Member | ID | Role |
| :-: | --- | :-: | --- |
| 1 | **Ahmed Osama Ashmawy Mohamed** | 1 | Medical Imaging and DICOM Developer |
| 2 | **Hussein Mohamed Hussein Saleh** | 21 | Backend Developer |
| 3 | **Amr Fekry El-Sayed Mohamed** | 33 | Database and HL7/FHIR Integration Engineer |
| 4 | **Anas Mohamed Abdelaziz El-Sheikh** | 16 | Frontend Developer |
| 5 | **Mazen Atef Awad Atlam** | 38 | Team Leader, AI and CDSS Engineer |

### Course & open-source acknowledgments

- Taught and supervised in the **Systems and Biomedical Engineering (SBME) Department**, Faculty of Engineering, Cairo University (*Healthcare Information System* course).
- Built on open healthcare standards and open-source tools, including **HL7 v2.5**, **HL7 FHIR R4**, **DICOM**, **WHO ICD-10**, **LOINC**, **PostgreSQL**, **Flask**, **SQLAlchemy**, **React**, **Orthanc**, **OHIF Viewer**, **pydicom/pynetdicom**, **MediaPipe**.

### Dataset citation

The CDSS fuzzy model (`ortho-fuzzy-v1.0`) was tuned and checked on demo radiographs from the **FracAtlas** dataset (CC BY 4.0), shipped in `cdss-service/demo/fracatlas/`:

> Abedeen, I., Rahman, M. A., Prottyasha, F. Z., Ahmed, T., Chowdhury, T. M., & Shatabda, S. (2023). FracAtlas: A Dataset for Fracture Classification, Localization and Segmentation of Musculoskeletal Radiographs. *Scientific Data*, 10, 521. https://doi.org/10.1038/s41597-023-02432-4

Dataset files: FigShare, https://doi.org/10.6084/m9.figshare.22363012. SNOMED CT content in this repository is a **fictional demo release** (DEMO-A…D → TEST-1…6); real SNOMED CT data requires a national licence.
