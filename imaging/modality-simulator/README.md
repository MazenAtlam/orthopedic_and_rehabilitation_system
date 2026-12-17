# Modality simulator

A stand-in for a CT/MR/X-ray scanner so the RIS → modality → PACS chain can be shown
without hardware. Images are synthetic phantoms, never patient data.

| Step | DICOM service | What happens |
|---|---|---|
| 1. Worklist | MWL C-FIND (`serve-mwl`, `worklist`) | Scheduled RIS orders are served as Modality Worklist items: AccessionNumber, MRN as PatientID, LOINC procedure code, station AE, start date/time. |
| 2. Start | MPPS "IN PROGRESS" | `acquire` moves the order to *arrived* → *in progress*; the technologist is recorded. |
| 3. Store | C-STORE / STOW | The series is stamped with the order's AccessionNumber and MRN and stored. |
| 4. Complete | PACS broker | HCIS matches the AccessionNumber, links the study and marks the order *completed* (MPPS "COMPLETED"). |
| 5. Check | C-ECHO, C-FIND | `echo` and `find --accession ACC…` query Orthanc over DIMSE. |

## Run

Use the backend virtual environment (pydicom and pynetdicom are installed there).
The default account is the seeded radiologist; give its password through the environment.

```powershell
$env:MODSIM_PASSWORD = "<demo password from the runbook>"
..\..\.venv\Scripts\python.exe modsim.py serve-mwl --port 11112
```

```powershell
..\..\.venv\Scripts\python.exe modsim.py worklist --port 11112 --modality CT
```

```powershell
..\..\.venv\Scripts\python.exe modsim.py acquire 12 --dimse
```

```powershell
..\..\.venv\Scripts\python.exe modsim.py find --accession ACC2026000012
```

`--dimse` also sends the images to Orthanc by C-STORE (AE `ORTHANC`, port 4242, see
`imaging/orthanc/orthanc.json`); without it the images go through the HCIS upload API only.

## Tests

```powershell
..\..\.venv\Scripts\python.exe -m pytest tests -q
```

The tests start in-process Worklist and Storage SCPs, so they need neither Orthanc nor HCIS.
