# HCIS Vercel deployment

Canonical source is `E:\Forth Year\First Term\HIS\orthopedic_and_rehabilitation_system-develop`.

- Vercel project [hcis-orthorehab](https://vercel.com/amralbahkiri-1726s-projects/hcis-orthorehab)
- Team `amralbahkiri-1726s-projects`
- Project ID `prj_RbbBGgkIkm4kAGRxkFiw9A6sERYd`
- Neon resource `neon-bistre-bridge` connected to the project's Preview and Production environments

## Production update of December 15, 2026

Deployment `dpl_12cSTrkvTonLcN6bJFcbvw2ZLHVT` serves the clinic, standalone EMR and Flask API. The previous version is recorded below. The preview and production health checks returned HTTP 200, as did direct navigation to /login, /ris and /emr/. Anonymous FHIR metadata requests returned HTTP 401.

Set SMTP_HOST and the associated sender and authentication settings for account verification and password reset. The hosted app disables local email files. Run Orthanc, OHIF, CDSS and the HL7 listeners separately.

## Previous deployment (December 10)

- Production deployment `dpl_7xYS6fo9pcPi2sn4JNem21yz4aqQ`, verified on 10 December 2026
- [Clinic sign-in](https://hcis-orthorehab.vercel.app/login), [clinic EMR route](https://hcis-orthorehab.vercel.app/clinical-emr), and [standalone EMR client](https://hcis-orthorehab.vercel.app/emr/)
- [Database readiness](https://hcis-orthorehab.vercel.app/healthz) returned HTTP 200 with `{"status":"ok"}`.
- Both web clients returned HTTP 200. FHIR metadata returned an `OperationOutcome` with HTTP 401 when called without a token. Staff and patient sign-in and authenticated FHIR reads passed against the local demo database.
- All 73 source files in the verified production deployment matched the staged bundle.

## Build and deploy an update

Apply code changes in the canonical folder. Use an installed Python 3 interpreter and the existing Node dependencies for `frontend` and `emr-client`. The Vercel runtime uses Python 3.12.

```powershell
py -3 deployment\vercel\stage.py --stage-parent 'E:\codex\HCIS-deploy\staging'
```

The command prints a new source directory and saves its file manifest beside it. Deploy that directory to `hcis-orthorehab` via the authenticated Vercel connector or a linked Vercel CLI. Build a preview first, check `/healthz` and both clients, then deploy the same bundle to Production. The Vercel project deploys a staged bundle from local source. Each local update needs a new deployment.

## Hosted configuration

Neon supplies `DATABASE_URL` or `POSTGRES_URL` for the runtime. The migration build prefers `DATABASE_URL_UNPOOLED` or `POSTGRES_URL_NON_POOLING`. `HCIS_MIGRATE_ON_BUILD=1` is set in Preview and Production. Both environments connect to the same hosted database, so review migration changes before deploying a preview. Vercel stores `SECRET_KEY` and `JWT_SECRET_KEY` as sensitive variables. The app runs with its production settings.

The hosted database was initialized with the schema. Local database records and demo accounts were not transferred. The release includes the two web clients and the Flask API. The Compose-based Orthanc and CDSS services require their own hosting.

Keep `.local`, `.env` files, database dumps, credentials, and dependency caches out of the deployment bundle.
