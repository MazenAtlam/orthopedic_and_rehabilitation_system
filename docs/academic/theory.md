# HCIS theory items and how they apply to this project

The master plan marks twelve requirements as *theory* (🔵): they are understood and
explained, not built. Each section states the concept and then where it shows up, or
deliberately does not, in the Orthopedic & Rehabilitation System.

| ID | Topic | One-line answer for this project |
|---|---|---|
| 1.6 | Healthcare levels | Secondary care with tertiary features (imaging, CDSS, inpatient ortho ward) and a primary-care-facing portal. |
| 1.7 | HCIS classification | An institutional HIS with departmental (RIS, LIS, billing), specialised (PACS viewer, CDSS) and patient-oriented (portal) parts. |
| 2.37 | ROI and TCO | Open-source stack keeps licence cost near zero; TCO is dominated by hosting, maintenance and training. |
| 3.24 | EHR selection criteria | Size, requirements, infrastructure, cost, maintainability and deployment led to a modular web build on open standards. |
| 7.11 | CPT | Procedures are coded with LOINC (orders) and a local service catalogue; CPT is licensed by the AMA and not bundled. |
| 7.12 | Categories of standards | See the classification table below. |
| 7.14 | Why "Level Seven" | HL7 defines content at OSI layer 7 (application); transport is TCP with MLLP framing. |
| 7.50 | HL7 v3 vs v2 | We use v2.5 pipe-delimited messages; v3 is XML derived from the RIM. |
| 7.51 | RIM vs our ERD | The RIM is an abstract cross-domain model; our ERD is a concrete schema for one application. |
| 8.1 | Build vs buy | Built (course, customisation, cost) on bought/open components (PostgreSQL, Orthanc, OHIF, YOLO). |
| 8.2 | Centralised vs distributed | One central database per facility, with FHIR and HL7 for exchange with other systems. |
| 8.5 | openEHR | Archetypes and templates explained; the patient record tables map loosely to openEHR archetypes. |

## 1.6 Healthcare levels

- **Primary care**: the first contact, such as the general practitioner, health unit or family medicine.
- **Secondary care**: specialist and hospital services that need a referral.
- **Tertiary care**: highly specialised centres with advanced diagnostics, surgery and intensive care.

Our services by level:

| Service | Level | Why |
|---|---|---|
| Patient portal: booking, profile, results, pain diary | Primary-facing | Self-service access and follow-up, close to the patient |
| Orthopaedic clinic, physiotherapy and rehab plans | Secondary | Specialist care after referral |
| Radiology (X-ray, CT, MR), lab orders, inpatient ADT for ORIF surgery | Secondary to tertiary | Hospital departments and ward stays |
| AI fracture detection (CDSS), 3D/MPR imaging, HL7 integration | Tertiary features | Advanced decision support and interoperability, typical of referral centres |

## 1.7 HCIS classification

Lecture 1 groups health information systems as **institutional** (hospital-wide), **departmental**, **specialised** and **patient-oriented** solutions. The project is an institutional system that contains all three other kinds:

- **Departmental**:
  - RIS worklist and reports (`/ris`);
  - laboratory results with LOINC and units;
  - billing and ICD-10 (`/billing`);
  - the HL7 interface engine (`/hl7`).
- **Specialised**:
  - PACS (Orthanc) and the OHIF viewer;
  - the image lab (MPR, 3D, filters, measurements);
  - the YOLOv8 CDSS service.
- **Patient-oriented**:
  - the portal pages (My Health Record, appointments, billing, results);
  - patient-reported allergies and pain scores;
  - consent.

## 2.37 Return on investment and total cost of ownership

**TCO** is the cost over the system's life:
- acquisition (licences, hardware, implementation);
- operation (hosting, power, support staff);
- maintenance (updates, security fixes, backups);
- training and change management;
- end of life (data migration).

**ROI** compares those costs with the benefits:
- less paper and duplicate imaging;
- faster turnaround;
- fewer coding errors and billing delays;
- better outcomes through decision support.

Applied here:

| Cost driver | Our choice | Effect on TCO |
|---|---|---|
| Licences | Flask, React, PostgreSQL, Orthanc, OHIF, Ultralytics (AGPL for the model) | Near zero, but AGPL obligations apply to the CDSS service |
| Hosting | Vercel (frontend + API) and a small VM or Docker host for Orthanc and the CDSS | Low monthly cost; GPU not required (CPU inference) |
| Maintenance | Automated tests across services, Alembic migrations, typed frontend | Cheaper upgrades and safer changes |
| Training | Role guides, consistent UI | Shorter onboarding |

Measurable benefits:
- RIS turnaround (request → signed report) on the RIS dashboard;
- billing holds released only after confirmed coding;
- one-click HL7/FHIR exchange instead of re-typing.

## 3.24 EHR selection criteria

| Criterion | Small orthopaedic centre (our target) | Decision |
|---|---|---|
| Institution size | Tens of users, one site | Web application, single PostgreSQL database |
| Requirements | EMR, imaging, rehab, billing, interoperability | Modular services: API, CDSS, PACS, HL7 gateway |
| Infrastructure | Limited IT staff, no on-site data centre | Cloud or a single Docker host; Windows-friendly local run |
| Cost | Tight budget | Open-source stack (see 2.37) |
| Maintainability | Student team now, small vendor later | Typed code, tests, migrations, documentation |
| Deployment | Fast iteration | Vercel for the web tier, Docker Compose for the full stack |

## 7.11 CPT (Current Procedural Terminology)

CPT codes describe *procedures and services* (for example an MRI of a lower-extremity joint, or a physical therapy evaluation) for billing, mainly in the USA. CPT is owned and licensed by the American Medical Association. The codes cannot be redistributed in an open project without a licence.

**What we do instead:**
- Orders use **LOINC** codes (open licence), e.g. `24816-1` CT Knee, `1988-5` CRP.
- Billing uses the facility's own **service catalogue** (Consultation, Physio session, X-ray imaging) with prices in EGP.
- Diagnoses use ICD-10 (WHO) and the fictional SNOMED demo release.
- If a licence is obtained, a `cpt_code` column on the service catalogue would carry CPT alongside the local code, the same way `icd10_code` is carried today.

## 7.12 Categories of standards

```mermaid
flowchart LR
  subgraph Messaging
    HL7v2[HL7 v2.5 ADT/ORM/ORU/SIU/QBP]
    FHIR[FHIR R4 REST]
    DICOMnet[DICOM DIMSE + DICOMweb]
  end
  subgraph Terminology
    ICD10[ICD-10 WHO]
    SNOMED[SNOMED CT - fictional demo]
    LOINC[LOINC]
    UCUM[UCUM units]
  end
  subgraph Document
    DICOMobj[DICOM objects / SR-style annotations]
    Report[Structured radiology report]
  end
  subgraph Application
    OHIF[OHIF viewer launch]
    OAuth[JWT bearer auth]
  end
  subgraph Architecture
    IHE[IHE Scheduled Workflow pattern]
    REST[RESTful services]
  end
```

| Category | Purpose | In this project |
|---|---|---|
| Messaging | Exchange data between systems | HL7 v2.5 over MLLP (`backend/app/hl7`, `hl7-gateway`); FHIR R4 (`/api/v1/fhir`); DICOM C-STORE/C-FIND/MWL and DICOMweb |
| Terminology | Shared meaning of codes | ICD-10, LOINC, UCUM, the fictional SNOMED → ICD-10 map |
| Document | Persistent clinical documents | DICOM images and annotations; the structured radiology report (indication, technique, findings, impression) |
| Application | How applications cooperate in the UI or session | OHIF launched with a study UID and viewer cookie; JWT for API calls |
| Architecture | Overall integration patterns | IHE Scheduled Workflow (order → worklist → acquisition → PACS → report); service-oriented REST design |

## 7.14 Why "Health Level Seven"

The OSI reference model has seven layers. Layer 7, the **application layer**, defines the meaning and structure of the data exchanged between applications. HL7 standardises exactly that level, so it took the name "Level Seven". It defines:
- which segments a message has (MSH, PID, PV1, ORC, OBR, OBX);
- which fields are required;
- what the codes mean.

Lower layers are not HL7's concern:
- TCP/IP carries the bytes;
- MLLP (`0x0B … 0x1C 0x0D`) only marks where a message starts and ends (`backend/app/hl7/mllp.py`).

## 7.50 HL7 v2.x versus HL7 v3

| | HL7 v2.x (used here) | HL7 v3 |
|---|---|---|
| Syntax | Pipe-delimited segments (`MSH|^~\&|...`), escape sequences | XML |
| Model | Bottom-up, built from implementation experience; optional fields and Z-segments allowed | Top-down, every message derived from the RIM |
| Flexibility | Very flexible, so each interface needs site agreements | Strict and unambiguous, but verbose and hard to implement |
| Adoption | The workhorse of hospital interfaces worldwide | Limited; its ideas live on in CDA and FHIR |

Example: the same patient identity in both.

```text
PID|1||MRN0000001^^^HCIS^MR||Example^Nour||19930312|F
```

```xml
<patient><id root="2.16.818.1.HCIS" extension="MRN0000001"/>
  <patientPerson><name><given>Nour</given><family>Example</family></name>
    <administrativeGenderCode code="F"/><birthTime value="19930312"/></patientPerson></patient>
```

## 7.51 The Reference Information Model (RIM) versus our ERD

The **RIM** is HL7 v3's abstract model of all healthcare information. It is built from a few backbone classes:
- **Act**: something done or observed, e.g. an order, an observation or a procedure.
- **Entity**: a person, organisation or material.
- **Role**: how an entity takes part in healthcare, e.g. patient or provider.
- **Participation**: how a role is involved in an act, e.g. author or subject.
- **ActRelationship**: a link between two acts.

Moods such as order, event and intent distinguish a requested act from a performed one.

Our **ERD** is a concrete relational schema for one application:

| RIM idea | Our table(s) |
|---|---|
| Entity (Person) in Role (Patient) | `patient` (with permanent `mrn`), `user` |
| Entity in Role (Provider) | `staff` (doctor, physiotherapist, radiologist) |
| Act, mood = order | `clinical_order` |
| Act, mood = event | `observation`, `encounter`, `scan`, `radiology_report` |
| Participation (author, performer) | Foreign keys such as `ordered_by`, `technologist_id`, `signed_by` |
| ActRelationship | `observation.order_id`, `clinical_order.scan_id`, `clinical_note.amends_note_id` |

The RIM is generic and meant for message design across domains. The ERD is optimised for queries, constraints and transactions in our application. FHIR resources and HL7 v2 segments are produced from the ERD when data leaves the system.

## 8.1 Build versus buy

| | Build (open, in-house) | Buy (commercial vendor) |
|---|---|---|
| Fit | Tailored to orthopaedics and rehab workflows | Generic, configured to fit |
| Cost | Development effort, low licence cost | Licence and support fees, faster start |
| Risk | Depends on the team's skills and continuity | Vendor lock-in, upgrade schedules set by the vendor |
| Interoperability | You must implement the standards yourself (we did: HL7, FHIR, DICOM) | Usually certified interfaces |

We **built** the application, because this is a course project and it needed specialised rehab and CDSS features. We **reused** mature open components for the hard parts: PostgreSQL, Orthanc (PACS), OHIF (viewer), YOLOv8 (detection). This hybrid is common in practice.

## 8.2 Centralised versus distributed records

- **Centralised**: one database holds the full record. It is simple, consistent and easy to back up. It is a single point of failure and a scaling limit.
- **Distributed or federated**: each facility keeps its own repository. A record locator or index plus exchange standards build the patient's view on demand.
- **Health information exchange (HIE)**: the network and agreements that let those repositories share data. Its components:
  - a master patient index;
  - consent;
  - messaging standards (HL7, FHIR, XDS).

Our design:
- Each installation is **centralised**: one PostgreSQL database and one Orthanc.
- It is ready to join a **distributed** network:
  - FHIR R4 endpoints, demonstrated by the separate `emr-client`;
  - HL7 v2 ADT/ORU/QBP exchange with the `hl7-gateway`;
  - a permanent MRN;
  - duplicate-patient detection;
  - consent flags that gate sharing and research export.

## 8.5 openEHR

openEHR separates the record into two layers:
1. A small, stable **reference model**: compositions, entries, data types.
2. Clinical knowledge written by clinicians as **archetypes**, which are reusable definitions of one concept (e.g. *blood pressure*, *adverse reaction risk*). Archetypes are combined and constrained into **templates** for a specific form or use case.

Data is queried with AQL. Open platforms such as EHRbase implement the server side.

How our tables would map:

| Our table | openEHR archetype |
|---|---|
| `allergy` | `openEHR-EHR-EVALUATION.adverse_reaction_risk` |
| `problem` | `openEHR-EHR-EVALUATION.problem_diagnosis` |
| `clinical_note` (SOAP) | `openEHR-EHR-COMPOSITION.progress_note` with sections |
| `observation` (pain 0–10) | `openEHR-EHR-OBSERVATION.story` / pain score |
| `observation` (ROM) | `openEHR-EHR-OBSERVATION.range_of_motion` |
| `radiology_report` | `openEHR-EHR-OBSERVATION.imaging_exam_result` |

A full openEHR server is out of scope. The mapping shows how the record could move to an archetype-based platform without changing its clinical meaning.
