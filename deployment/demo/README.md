# Temporary online demo

The clinic and EMR run on Vercel. The imaging and HL7 services run on the designated Windows host for synthetic examples. Keep the host awake and connected. Do not use real patient information. The channel expires on 16 December 2026 at 22:10 Cairo time.

The demo host pulls encrypted work over HTTPS. Only the public X25519 identity is included in the Vercel bundle. The private identity, Orthanc database, overlays, gateway message log and CA certificates stay in the private work directory. Never publish those files. The queue uses a dedicated hcis_demo.jobs table, separate from the clinical tables. A worker fetch removes abandoned jobs older than two minutes. The clinic application continues to enforce user and study permissions.

The regular staging command leaves this feature off. For the paired release, stage with the optional --demo-interface flag pointing to public.json. Never pass a private key. The launcher for this machine is HCIS-Demo.ps1 in the chat outputs. Use its Status, Stop or Start action before expiry. Stopping the demo has no effect on PyCharm's local services. Restarting after expiry requires a new pairing and deployment. There is no scheduled renewal.

Keep uploads small. Use a single synthetic DX image for CDSS. Large uploads may exceed the serverless request limit. Queue polling adds latency. A successful SMTP test against a local inbox does not confirm real delivery. The live deployment needs a verified sender and SMTP credentials on Vercel, then a redeploy and delivery check.
