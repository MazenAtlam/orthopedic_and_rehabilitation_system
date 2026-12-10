"""End-to-end smoke test of a RUNNING service against a RUNNING Orthanc.

Uploads every case in demo/manifest.csv (made by make_demo_dicoms.py), calls
POST /internal/analyze, and checks the status code against the manifest. Also
checks that each MONOCHROME1 file gives the same boxes as its MONOCHROME2 twin
and that every 200 response passes the contract schema.

Defaults read the same environment variables as the service, so inside the
cdss container this needs no arguments:
    docker compose exec cdss-service python scripts/smoke_test.py
Locally (fake Orthanc + gunicorn on the host):
    python scripts/smoke_test.py --demo demo --cdss http://127.0.0.1:5001
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path
from typing import Any

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.schemas import AnalyzeResponse  # noqa: E402


def upload(orthanc: str, auth: tuple[str, str], path: Path) -> str:
    resp = requests.post(
        f"{orthanc}/instances",
        data=path.read_bytes(),
        auth=auth,
        headers={"Content-Type": "application/dicom", "Expect": ""},
        timeout=60,
    )
    resp.raise_for_status()
    study: str = resp.json()["ParentStudy"]
    return study


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--demo", type=Path, default=Path(os.environ.get("DEMO_DIR", "/app/demo"))
    )
    p.add_argument(
        "--orthanc", default=os.environ.get("ORTHANC_URL", "http://localhost:8042")
    )
    p.add_argument("--user", default=os.environ.get("ORTHANC_USERNAME", "orthanc"))
    p.add_argument("--password", default=os.environ.get("ORTHANC_PASSWORD", "orthanc"))
    p.add_argument(
        "--cdss",
        default=f"http://127.0.0.1:{os.environ.get('CDSS_PORT', '5001')}",
    )
    p.add_argument("--key", default=os.environ.get("CDSS_SERVICE_KEY", ""))
    args = p.parse_args()

    auth = (args.user, args.password)
    headers = {"X-Service-Key": args.key}
    health = requests.get(f"{args.cdss}/internal/health", headers=headers, timeout=10)
    print(f"health {health.status_code} {health.json()}")
    if health.status_code != 200:
        return 1

    rows = list(csv.DictReader((args.demo / "manifest.csv").open()))
    failures = 0
    results: dict[str, dict[str, Any]] = {}
    for scan_id, row in enumerate(rows, start=1000):
        files = [args.demo / f.strip() for f in row["file"].split("+")]
        if (
            len(files) > 1
        ):  # "a.dcm + b.dcm": second path is relative to the first's folder
            files = [files[0]] + [files[0].parent / Path(f).name for f in files[1:]]
        study = ""
        for f in files:
            study = upload(args.orthanc, auth, f)
        resp = requests.post(
            f"{args.cdss}/internal/analyze",
            headers=headers,
            json={"scan_id": scan_id, "orthanc_id": study},
            timeout=120,
        )
        ok = str(resp.status_code) == row["expect"]
        detail = ""
        body = resp.json()
        if resp.status_code == 200:
            try:
                AnalyzeResponse.model_validate(body)
            except Exception as exc:  # noqa: BLE001
                ok, detail = False, f"schema: {exc}"
            results[row["file"]] = body
            detail = detail or f"{body['finding']} conf={body['confidence']}"
        else:
            detail = body.get("error", {}).get("message", "")
        failures += 0 if ok else 1
        print(
            f"{'PASS' if ok else 'FAIL'} {resp.status_code} (expect {row['expect']}) "
            f"{row['file']}: {detail}"
        )

    for name, body in results.items():
        if name.endswith("_mono1.dcm"):
            twin = results.get(name.replace("_mono1.dcm", "_mono2.dcm"))
            same = twin is not None and twin["detections"] == body["detections"]
            failures += 0 if same else 1
            print(
                f"{'PASS' if same else 'FAIL'} MONOCHROME1 == MONOCHROME2 boxes: {name}"
            )

    print(f"\n{'ALL PASSED' if failures == 0 else f'{failures} FAILED'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
