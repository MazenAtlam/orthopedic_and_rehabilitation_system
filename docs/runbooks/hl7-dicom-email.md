# HL7 v2.5, the modality simulator and email

## HL7 v2.5 over MLLP

* **Builder/parser/validator**: `backend/app/hl7/` (delimiters `|^~\&`, escapes `\F\ \S\ \R\ \E\ \T\`,
  segments MSH, EVN, PID, PD1, PV1, NK1, ORC, OBR, OBX, AL1, DG1, MSA, QPD, RCP, and the
  documented Z-segment `ZRH`).
* **Events** (written to the `hl7_message` outbox in the same transaction as the change):

| Event in HCIS | Message |
| --- | --- |
| Patient registers | ADT^A04 |
| Demographics change | ADT^A08 |
| Inpatient admit / transfer / discharge | ADT^A01 / A02 / A03 |
| Imaging or lab order created, scheduled, cancelled | ORM^O01 (NW / SC / CA) |
| Lab result final, radiology report signed | ORU^R01 |
| Appointment booked / rescheduled / cancelled | SIU^S12 / S13 / S15 |

* **Transport**: MLLP framing `0x0B … 0x1C 0x0D` over TCP. `hl7-gateway` is a separate RIS/LIS
  receiving application (own SQLite store) that answers ACK AA/AE/AR, builds a worklist from
  ORM and can query the EMR with QBP^Q21; the EMR listener (`scripts/hl7_listener.py`) answers
  RSP^K21 with the patient's demographics found by MRN.
* **Reliability**: failed sends are retried with back-off; duplicates are suppressed by
  control ID; any message can be replayed from the *HL7 Interface* page, which shows the raw
  message, each segment and field with its meaning, the ACK and the status.

Demo: register a patient → *HL7 Interface* shows ADT^A04 with ACK AA. Query from the gateway:

```powershell
cd hl7-gateway
..\.venv\Scripts\python.exe -m hl7gw --db ..\.local\hl7gw.sqlite3 query MRN0000001
```

## Modality simulator (MWL, MPPS-style status, C-STORE, C-FIND)

See `imaging/modality-simulator/README.md`. In short: schedule an imaging order in the RIS →
`modsim.py worklist` lists it → `modsim.py acquire <order_id> --dimse` stamps AccessionNumber
and MRN into a synthetic series, stores it in Orthanc and HCIS links it to the order (PACS
broker) → `modsim.py find --accession ACC…` queries Orthanc.

## Email (verification and password reset)

Every email is written to `MAIL_OUTBOX_DIR` and, in demo mode, listed at `/dev/mailbox`. To also
deliver real mail, put your SMTP settings in `.env` (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`,
`SMTP_PASSWORD`, `SMTP_STARTTLS`). Links point to `FRONTEND_URL`. Tokens are random, stored
only as SHA-256 hashes, expire after `ACCOUNT_TOKEN_MINUTES` (30) and work once.
