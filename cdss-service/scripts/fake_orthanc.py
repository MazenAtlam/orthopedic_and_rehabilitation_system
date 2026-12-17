"""Minimal in-memory stand-in for Orthanc, for running the service WITHOUT Docker.

Implements only what the CDSS service and the upload script use:
    POST /instances                    upload a DICOM file (returns ID, ParentStudy)
    GET  /studies/{id}                 study with MainDicomTags.StudyInstanceUID
    GET  /studies/{id}/instances       expanded instance list
    POST /instances/{id}/anonymize     anonymized copy (patient tags replaced)
    GET  /system                       liveness
Identifiers are computed like Orthanc does (SHA-1 of the DICOM UIDs), so IDs
match what a real Orthanc would return for the same files.

This is a test double. Use the real Orthanc from docker-compose for integration.

    python scripts/fake_orthanc.py --port 8042 --user orthanc --password orthanc
"""

from __future__ import annotations

import argparse
import hashlib
import io
from typing import Any

import pydicom
from flask import Flask, Response, abort, jsonify, request


def orthanc_hash(*parts: str) -> str:
    h = hashlib.sha1("|".join(parts).encode()).hexdigest()
    return "-".join(h[i : i + 8] for i in range(0, 40, 8))


def create_fake_orthanc(user: str | None = None, password: str | None = None) -> Flask:
    app = Flask(__name__)
    instances: dict[str, bytes] = {}
    study_of: dict[str, str] = {}
    study_uid_of: dict[str, str] = {}

    @app.before_request
    def _auth() -> None:
        if user is None:
            return
        auth = request.authorization
        if auth is None or auth.username != user or auth.password != password:
            abort(401)

    @app.get("/system")
    def system() -> Any:
        return jsonify({"Name": "FakeOrthanc", "Version": "test-double"})

    @app.post("/instances")
    def upload() -> Any:
        data = request.get_data()
        try:
            ds = pydicom.dcmread(io.BytesIO(data))
        except Exception:
            return jsonify({"HttpError": "Bad Request"}), 400
        pid = str(ds.get("PatientID", ""))
        study = orthanc_hash(pid, ds.StudyInstanceUID)
        inst = orthanc_hash(
            pid, ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.SOPInstanceUID
        )
        instances[inst] = data
        study_of[inst] = study
        study_uid_of[study] = str(ds.StudyInstanceUID)
        return jsonify({"ID": inst, "ParentStudy": study, "Status": "Success"})

    @app.get("/studies/<study_id>")
    def study(study_id: str) -> Any:
        if study_id not in study_uid_of:
            return jsonify({"HttpError": "Unknown resource"}), 404
        tags = {"StudyInstanceUID": study_uid_of[study_id]}
        return jsonify({"ID": study_id, "Type": "Study", "MainDicomTags": tags})

    @app.get("/studies/<study_id>/instances")
    def study_instances(study_id: str) -> Any:
        ids = [i for i, s in study_of.items() if s == study_id]
        if not ids:
            return jsonify({"HttpError": "Unknown resource"}), 404
        return jsonify(
            [{"ID": i, "Type": "Instance", "ParentStudy": study_id} for i in ids]
        )

    @app.post("/instances/<instance_id>/anonymize")
    def anonymize(instance_id: str) -> Any:
        if instance_id not in instances:
            return jsonify({"HttpError": "Unknown resource"}), 404
        ds = pydicom.dcmread(io.BytesIO(instances[instance_id]))
        ds.PatientName = "Anonymized1"
        ds.PatientID = orthanc_hash("anon", instance_id)[:17]
        for kw in ("PatientBirthDate", "InstitutionName", "AccessionNumber"):
            if kw in ds:
                delattr(ds, kw)
        out = io.BytesIO()
        ds.save_as(out, enforce_file_format=True)
        data = out.getvalue()
        # Streamed in 64 KB chunks: one large write from the dev server is
        # sometimes cut short by the Windows socket layer (flaky tests).
        chunks = (data[i : i + 65536] for i in range(0, len(data), 65536))
        return Response(chunks, mimetype="application/dicom")

    return app


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8042)
    p.add_argument("--user", default="orthanc")
    p.add_argument("--password", default="orthanc")
    args = p.parse_args()
    create_fake_orthanc(args.user, args.password).run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
