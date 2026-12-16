# Local submission walkthrough

Open the project in PyCharm. On a new database run **1. Database (PostgreSQL)** and **2. Migrate + seed demo data**. Start **HCIS: Run all**, then run **Health check**. Orthanc runs as a Windows service. The clinic opens at `http://localhost:5173`, and the separate FHIR EMR opens at `http://localhost:5174`. Use the fictional accounts in the README.

The local launcher permits registration and password login without an email verification step. The existing optional resend, verification, and password recovery routes remain available. Local messages can be inspected through the development mailbox.

| Statement area | System path | Acceptance check |
| --- | --- | --- |
| a–d | Sign In, My Profile, Patients, Appointments, EMR, Rehab, Billing | Check roles, patient ownership, registration, scheduling and payment changes with demo data. |
| e | Dashboard & Reports | Check the workload, patient and financial views. Compare top diagnoses with ICD-10 entries in records and billing. |
| f | Orthanc DICOM & CDSS | Analyze one synthetic DX image. Check its overlay, clinician review and patient visibility. |
| g | OHIF and Image Lab | Open an authorized study. Compare axial, sagittal and coronal views, use the volume view, adjust contrast and apply filters. |
| h | Standalone FHIR EMR and HL7 Interface | Read appointments and records as permitted. Check HL7 message handling and MLLP acknowledgment. |
| i | Billing, DICOM comparison and patient imaging | Check ICD-10 reporting, load a second study side by side and reopen a saved imaging note. |
| User addition | Prescriptions and My Health Record | Download the PDF as staff and as the owning patient. Check that a second patient is denied access. |
| User addition | Operations | Add a supply, receive or issue stock, inspect the movement history, and confirm that negative stock is rejected. |

The three role guides are in `docs/user-guides/`. The architecture, schema, and presentation materials are in `docs/architecture/`, `docs/database/`, and `docs/presentation/`. Inventory adds `stock_item` and `stock_movement` to the schema. The old model evaluation in Operations records historical work. Current CDSS behavior is documented in `cdss-service/README.md`.

The checks use functional, integration, regression, and browser testing. Clinical output remains for a course prototype and must be reviewed by a clinician. The rules produce image flags and an evidence score. No diagnostic performance was measured for the new rules.
