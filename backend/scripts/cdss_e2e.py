"""End-to-end check of Workstream C against the REAL CDSS service and Orthanc.

Runs inside the backend container (or any shell with the backend's env vars):

    docker compose cp cdss-service/demo/valid/synthetic_00_mono2.dcm \
        backend:/tmp/ok.dcm
    docker compose cp cdss-service/demo/invalid/wrong_modality_ct.dcm \
        backend:/tmp/ct.dcm
    docker compose exec backend python -m scripts.cdss_e2e /tmp/ok.dcm \
        --invalid /tmp/ct.dcm

Steps: upload the DICOM to Orthanc (stands in for POST /scans, F16), register
the scan for the demo patient, then exercise C1-C4 through the Flask routes
with real JWTs: analyze, visibility, review, double review, overlay, FHIR,
audit. Needs the demo seed (DEMO_MODE=1). Prints PASS/FAIL per check and exits
1 if any check fails. Writes only demo rows (one scan, results, audit rows).
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

from flask.testing import FlaskClient
from sqlalchemy import func, select

from app import create_app
from app.models import AuditLog, Patient, User
from app.services.imaging import register_study
from scripts.seed import ADMIN, DEMO_PASSWORD, OTHER, PATIENT, STAFF

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}{'  -> ' + detail if detail else ''}")
    if not ok:
        FAILURES.append(name)


def orthanc(config: Any, method: str, path: str, data: bytes | None = None) -> Any:
    base = str(config["ORTHANC_URL"]).rstrip("/")
    token = base64.b64encode(
        f"{config['ORTHANC_USER']}:{config['ORTHANC_PASSWORD']}".encode()
    ).decode()
    req = urllib.request.Request(
        f"{base}{path}",
        data=data,
        method=method,
        headers={"Authorization": f"Basic {token}", "Expect": ""},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:  # nosec B310
        return json.loads(resp.read())


def upload_and_register(app: Any, dicom: Path) -> int:
    uploaded = orthanc(app.config, "POST", "/instances", dicom.read_bytes())
    study_id = uploaded["ParentStudy"]
    study = orthanc(app.config, "GET", f"/studies/{study_id}")
    study_uid = study["MainDicomTags"]["StudyInstanceUID"]
    engine = app.extensions["ortho_db"]
    with engine.begin() as connection:
        staff_user = connection.scalar(select(User.user_id).where(User.email == STAFF))
        patient_id = connection.scalar(
            select(Patient.patient_id)
            .join(User, Patient.user_id == User.user_id)
            .where(User.email == PATIENT)
        )
        row = register_study(
            connection,
            int(staff_user),
            {
                "patient_id": int(patient_id),
                "study_uid": study_uid,
                "orthanc_id": study_id,
                "modality": "DX",
                "body_part": "Demo",
            },
        )
    return int(row["scan_id"])


def login(client: FlaskClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD}
    )
    if resp.status_code != 200:
        sys.exit(f"login failed for {email}: {resp.status_code} (is the demo seeded?)")
    return {"Authorization": f"Bearer {resp.get_json()['access_token']}"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("dicom", type=Path, help="a valid single-image DX/CR file")
    parser.add_argument("--invalid", type=Path, help="a file the service must reject")
    args = parser.parse_args()

    app = create_app()
    client = app.test_client()
    with app.app_context():
        scan_id = upload_and_register(app, args.dicom)
    print(f"scan_id={scan_id} registered for {PATIENT}")

    staff, patient = login(client, STAFF), login(client, PATIENT)
    other, admin = login(client, OTHER), login(client, ADMIN)
    base = "/api/v1"

    for who, hdr in (("patient", patient), ("admin", admin)):
        code = client.post(f"{base}/scans/{scan_id}/analyze", headers=hdr).status_code
        check(f"C1 analyze as {who} is 403", code == 403, str(code))

    resp = client.post(f"{base}/scans/{scan_id}/analyze", headers=staff)
    result = resp.get_json() or {}
    check(
        "C1 analyze as staff is 201",
        resp.status_code == 201,
        json.dumps(result, default=str),
    )
    if resp.status_code != 201:
        return 1
    rid = result["result_id"]
    check("C1 stored as pending", result["review_status"] == "pending")
    check("C1 no overlay_path", "overlay_path" not in result)
    check(
        "C1 D3 confidence rule",
        (result["confidence"] is None) == (result["detections"] == []),
    )
    print(f"      finding={result['finding']!r} confidence={result['confidence']}")

    path = f"{base}/scans/{scan_id}/cdss-result"
    staff_get = client.get(path, headers=staff)
    check(
        "C2 staff sees pending",
        staff_get.status_code == 200 and staff_get.get_json()["result_id"] == rid,
    )
    check(
        "C2 patient gets 404 while pending",
        client.get(path, headers=patient).status_code == 404,
    )
    overlay = client.get(result["overlay_url"], headers=staff)
    png_ok = overlay.status_code == 200 and overlay.data[:8] == b"\x89PNG\r\n\x1a\n"
    check(
        "C4 staff overlay PNG",
        png_ok,
        "" if png_ok else f"{overlay.status_code}: is the overlay volume shared?",
    )
    check(
        "C4 patient overlay 404 while pending",
        client.get(result["overlay_url"], headers=patient).status_code == 404,
    )

    review = f"{base}/cdss-results/{rid}/review"
    code = client.patch(
        review, headers=patient, json={"review_status": "accepted"}
    ).status_code
    check("C3 review as patient is 403", code == 403, str(code))
    code = client.patch(
        review, headers=staff, json={"review_status": "accepted", "reviewed_by": 1}
    ).status_code
    check("C3 reviewed_by in body is refused", code == 422, str(code))
    accepted = client.patch(review, headers=staff, json={"review_status": "accepted"})
    check("C3 accept is 200", accepted.status_code == 200)
    check(
        "C3 reviewed_by from JWT",
        (accepted.get_json() or {}).get("reviewed_by") is not None,
    )
    code = client.patch(
        review, headers=staff, json={"review_status": "rejected"}
    ).status_code
    check("C3 double review is 409", code == 409, str(code))

    own = client.get(path, headers=patient)
    check(
        "C2 patient sees own accepted result",
        own.status_code == 200 and own.get_json()["result_id"] == rid,
    )
    check(
        "C2 other patient gets 404",
        client.get(path, headers=other).status_code == 404,
    )
    check(
        "C4 patient overlay after accept",
        client.get(result["overlay_url"], headers=patient).status_code == 200,
    )
    check(
        "C4 other patient overlay 404",
        client.get(result["overlay_url"], headers=other).status_code == 404,
    )

    report = client.get(f"{base}/fhir/DiagnosticReport/{rid}", headers=patient)
    body = report.get_json() or {}
    check(
        "C5 FHIR report final, no boxes",
        report.status_code == 200
        and body.get("status") == "final"
        and "detections" not in json.dumps(body, default=str),
    )

    with app.app_context():
        engine = app.extensions["ortho_db"]
        with engine.connect() as connection:
            audits = connection.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.resource.in_([f"scan/{scan_id}", f"cdss_result/{rid}"]))
            )
    check("audit rows for analyze and review", int(audits or 0) >= 3, str(audits))

    if args.invalid:
        with app.app_context():
            bad_scan = upload_and_register(app, args.invalid)
        bad = client.post(f"{base}/scans/{bad_scan}/analyze", headers=staff)
        message = ((bad.get_json() or {}).get("error") or {}).get("message", "")
        check("C1 service 422 passed through", bad.status_code == 422, message)

    print("\nALL PASSED" if not FAILURES else f"\n{len(FAILURES)} FAILED")
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
