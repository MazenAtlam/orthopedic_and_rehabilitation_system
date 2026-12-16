# Clinical staff guide

Sign in with a staff account (demo: `doctor1@hcis.test`, `physio1@hcis.test`,
`radiologist1@hcis.test`). The sidebar shows what your role may use.

## Patients and the clinical record
1. **Patients** → search by name, MRN or national ID → open the chart.
2. The chart shows the **summary card** (allergies, active problems, medications, last results,
   reminders) and tabs: Summary, Notes & Encounters, Orders, Diagnoses.
3. Add **allergies** and **problems** (active / resolved / historical).
4. Write a **SOAP note** (Subjective, Objective, Assessment, Plan). Notes are amended, never deleted.
5. **Encounters**: start outpatient or inpatient (inpatient needs a bed/location → ADT^A01),
   transfer (A02), close/discharge (A03). Closing shows any diagnosis still pending coding.
6. **Duplicates**: the system warns when a new patient looks like an existing one.

## Orders, lab results and the RIS
1. **Orders** tab → choose an imaging, lab or rehab item from the LOINC catalogue, priority
   and indication → an accession number is created for imaging and ORM^O01 is sent.
2. **RIS Worklist & Orders**: filter by status/modality; *Schedule* (time, device, radiologist),
   *Arrived*, *In progress*. The modality simulator or an upload with the same accession number
   completes the order.
3. Lab results: enter value and unit; units are normalised and flagged H/L/N; ORU^R01 is sent.
4. Radiologists write the report (Indication, Technique, Findings, Impression) and **sign** it as
   final. Doctors may draft a preliminary report.

## Imaging, AI and the Image Lab
1. **Orthanc DICOM & CDSS** → choose the patient's study (or upload a DICOM file).
2. Left: study list, then Measurements & Notes. Right: viewer, then the AI row.
3. **Image Lab**: zoom, pan, rotate, window/level (Bone, Soft tissue presets), axial/sagittal/
   coronal MPR, 3D volume, sharpen/smooth/denoise (original vs processed), measure distance,
   angle, area; annotations are saved with study/series/slice references.
   **Save annotated image to record** stores the view with its drawings in the patient record
   (*Annotated images in record*); the patient can see it too.
4. **Compare**: two independent panes (previous vs current, or CT vs MR).
5. **Bone segmentation** → bone volume and *Download STL* for 3D printing/CAD.
6. **AI**: *Run Analysis* → boxes, a finding and the **fracture probability (%)** → **Accept** or
   **Reject**. Patients see only accepted results. *Explain this result* shows an occlusion heatmap.
7. Doctors can **remove** a study (archived, original kept).
8. OHIF buttons open the PACS viewer in Basic, MPR or 3D layout, or two studies side by side.

## Coding
**Diagnoses** tab → search a SNOMED CT concept → review the ICD-10 suggestion and advice →
confirm or correct. Invoices for that diagnosis are held until you confirm.

## Rehabilitation
**Rehab & Physio Plans** → create a plan, log sessions (pain 0–10, range of motion) and see the
trend charts. The **home exercise coach** card shows the patient's adherence and attempts; set
the allowed difficulty range, maximum pain and practice days per week (*Save limits*).

## Operations
**Operations** → smart waiting list (who should be scheduled first, with reasons) and the
what-if simulator (rooms, slot length, hours, demand, no-shows → wait time and backlog).
