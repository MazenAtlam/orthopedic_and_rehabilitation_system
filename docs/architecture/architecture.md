# System architecture

The system is a layered, institutional HCIS (HIS + EMR + RIS + mini-PACS + CDSS) for an
orthopedic and rehabilitation centre. Every part talks through a standard: REST/JSON inside
the web app, HL7 v2.5 over MLLP between applications, HL7 FHIR R4 for the external EMR client,
and DICOM (DIMSE and DICOMweb) for images.

## Components

```mermaid
flowchart LR
  subgraph Clients
    WEB[React web app<br/>admin / staff / patient]
    EMR[EMR client<br/>FHIR R4 only]
    MOD[Modality simulator<br/>pynetdicom]
  end
  subgraph Server
    NGX[Nginx<br/>single entry, rate limits,<br/>viewer gate]
    API[Flask API<br/>auth, RBAC, EMR, RIS,<br/>billing, coding, HL7, FHIR]
    DB[(PostgreSQL<br/>38 tables, audit log)]
    CDSS[CDSS service<br/>YOLOv8s + heatmaps]
    ORT[(Orthanc PACS<br/>DICOMweb + OHIF)]
    GW[HL7 gateway<br/>RIS/LIS, MLLP 2575]
    LST[EMR HL7 listener<br/>MLLP 2576 + outbox retry]
  end
  WEB -- HTTPS JSON --> NGX --> API
  WEB -- OHIF / DICOMweb --> NGX --> ORT
  EMR -- FHIR R4 --> NGX
  API --> DB
  API -- REST + service key --> CDSS
  CDSS -- anonymised DICOM --> ORT
  API -- REST --> ORT
  API -- ADT/ORM/ORU/SIU over MLLP --> GW
  GW -- QBP^Q21 --> LST -- RSP^K21 --> GW
  MOD -- MWL C-FIND --> MOD
  MOD -- C-STORE --> ORT
  MOD -- upload + accession --> API
```

| Layer | Runs as | Port (local) |
| --- | --- | --- |
| Web app (React, Vite) | `frontend` | 5173 |
| EMR client (FHIR) | `emr-client` | 5174 |
| Backend API (Flask) | `backend` | 5000 |
| CDSS service (Flask, PyTorch) | `cdss-service` | 5001 |
| PostgreSQL | portable runtime or container | 55432 local / 5432 Docker |
| Orthanc (PACS, DICOMweb, OHIF) | Windows service or container | 8042 HTTP, 4242 DICOM |
| HL7 gateway (RIS/LIS) | `hl7-gateway` | 2575 MLLP |
| EMR HL7 listener | `backend/scripts/hl7_listener.py` | 2576 MLLP |
| Modality worklist (simulator) | `imaging/modality-simulator` | 11112 DICOM |

The three-tier split (EHR web viewer, application server, data/archive layer, gateway) maps
to Lecture 3: the web app is the viewer, Flask is the application server, PostgreSQL + Orthanc
are the stores, and the HL7/FHIR interfaces are the EHR gateway.

## Main data flows

### Outpatient visit with imaging (RIS + PACS broker + CDSS)

```mermaid
sequenceDiagram
  participant D as Doctor
  participant API as HCIS API
  participant R as RIS (HL7 gateway)
  participant M as Modality
  participant P as Orthanc
  participant AI as CDSS
  participant Rad as Radiologist
  D->>API: order XR knee (LOINC, indication)
  API->>API: accession ACC2026000012, status requested
  API->>R: ORM^O01 (NW) over MLLP
  R-->>API: ACK AA
  API->>API: schedule (device, time) → ORM^O01 (SC)
  M->>API: MWL C-FIND (scheduled orders)
  M->>M: stamp AccessionNumber + MRN in DICOM
  M->>P: C-STORE images
  M->>API: upload/notify → broker links by accession → completed
  D->>AI: analyze study
  AI->>P: anonymised instance
  AI-->>API: boxes + finding (no percentages) → pending review
  Rad->>API: report Indication/Technique/Findings/Impression, sign final
  API->>R: ORU^R01 (TX OBX segments)
  API-->>D: report + accepted AI result in the patient chart
```

### Account security (C9/C10)

Registration creates the user unverified and emails a single-use, 30-minute, hashed token as a
button link (`/verify-email?token=…`). Login is refused with `email_not_verified` until it is
used. "Forgot password" always answers the same, and the emailed link opens `/reset-password`;
the token is checked, used once, and all sessions are revoked.

### Coding (SNOMED CT → ICD-10)

Clinician picks a concept from the local (fictional demo) release → map rules suggest ICD-10
codes by group/priority/advice → clinician confirms or corrects → only confirmed codes are
assigned. Invoices linked to an unconfirmed diagnosis are on **billing hold** until coding is done.

### Real-time sync (B3.1)

Every change is written to the append-only `audit_log`. `GET /api/v1/events/stream` (Server-Sent
Events) watches it and sends only a topic (`appointment`, `order`, …) and an id, never patient
data. The browser refetches the open views. Patients only get events about their own record.

## Security

- JWT access tokens (short) + refresh cookie (HttpOnly, SameSite, CSRF origin check), token
  revocation list, password version claim (all sessions die on password change).
- bcrypt hashes; 5 failed logins → temporary block; rate limits in Flask and Nginx.
- RBAC on every endpoint plus ownership checks (patients only see their own data; admins do
  not read clinical notes or images).
- Append-only audit log (database trigger), viewable by admins (Access Log page).
- The OHIF/DICOMweb gate: Nginx `auth_request` asks the backend before every image request;
  only studies in the caller's short-lived viewer cookie pass.
- CDSS gets an anonymised copy only; research export is pseudonymised and needs consent.
