# Administrator guide

Sign in at the web app with an admin account (demo: `admin@hcis.test`). Admins manage the
institution; they do not read clinical notes or images.

| Task | Where | Steps |
| --- | --- | --- |
| Create staff or admin accounts | **User Management** | *Add user* → role, staff type (doctor, physiotherapist, radiologist, nurse), email (`username@example.com`), 11-digit phone → Save. |
| Activate / deactivate a user | **User Management** | Toggle the status. Deactivated users cannot sign in; their records stay. |
| Set service prices | **Billing & ICD-10** → Services | Edit price → Save. New invoices use the new price. |
| Invoices and payments | **Billing & ICD-10** | Open an invoice → *Record payment* (cash/card). An invoice on **billing hold** cannot be paid until its diagnosis is coded. Insurance coverage splits the total into insurer and patient shares. |
| Reports | **Dashboard & Reports** | Patient statistics, appointments, revenue, outstanding balances, diagnosis (ICD-10) filters, charts. |
| Operations | **Operations** | Smart waiting list, what-if scheduling simulator, AI model evaluation, and **storage consistency** (database vs PACS). |
| Audit | **Access Log** | Filter by action, resource and date. Viewing the log is itself logged. |
| Coding quality | **Coding & Data Quality** | Pending diagnoses, terminology releases (import, validate, activate). |
| HL7 | **HL7 Interface** | Every message with raw text, parsed segments, ACK, status; retry or replay failed messages. |
| Backup | terminal | `python -m scripts.backup create`, `verify`, `restore` — see `docs/runbooks/backup-restore.md`. |
