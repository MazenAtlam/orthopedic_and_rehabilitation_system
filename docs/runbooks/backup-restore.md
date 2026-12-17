# Backup and restore (disaster-recovery demo, B3.6)

`backend/scripts/backup.py` backs up both stores the system needs:

| Part | How | File |
| --- | --- | --- |
| Database | `pg_dump -Fc` (custom format) | `database.dump` |
| Images | Orthanc `GET /studies/{id}/archive` per study | `pacs/<id>.zip` |
| Proof | sizes, SHA-256 hashes, row counts, Alembic revision | `manifest.json` |

```powershell
cd backend
$env:DATABASE_URL = "postgresql+psycopg://hcis_user:<password>@127.0.0.1:55432/hcis_db"
$env:ORTHANC_URL = "http://127.0.0.1:8042"; $env:ORTHANC_USER = "orthanc"; $env:ORTHANC_PASSWORD = "<password>"
..\.venv\Scripts\python.exe -m scripts.backup create            # -> backups\<UTC time>\
..\.venv\Scripts\python.exe -m scripts.backup verify ..\backups\<folder>
..\.venv\Scripts\python.exe -m scripts.backup restore ..\backups\<folder>   # asks you to type "restore"
```

Restore refuses a backup whose hashes do not match, replaces the database (`pg_restore --clean`),
re-uploads every study ZIP to Orthanc and reports any row-count difference (none means the
restore is exact). The automated test `backend/tests/integration/test_backup.py` dumps the test
database, restores it into a fresh database, compares row counts and checks that a tampered
dump is rejected.

Demo for the discussion: create a backup → delete a demo patient's appointment in the UI →
restore → the appointment is back and the row counts match.

Backups hold patient data: keep them encrypted and out of git (`/backups/` is ignored).
