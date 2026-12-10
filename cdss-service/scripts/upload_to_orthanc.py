"""Upload DICOM files to Orthanc and print the study ID to pass as orthanc_id.

Works with the real Orthanc and with scripts/fake_orthanc.py. Stands in for
POST /scans (F16) until Ahmed and Hussein's route exists.

    python scripts/upload_to_orthanc.py demo/valid/synthetic_00_mono2.dcm \
        --url http://localhost:8042 --user orthanc --password orthanc
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import requests


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--url", default="http://localhost:8042")
    p.add_argument("--user", default="orthanc")
    p.add_argument("--password", default="orthanc")
    args = p.parse_args()

    failed = 0
    print(f"{'file':50} {'orthanc_id (study)':45} instance")
    for f in args.files:
        resp = requests.post(
            f"{args.url.rstrip('/')}/instances",
            data=f.read_bytes(),
            auth=(args.user, args.password),
            headers={"Content-Type": "application/dicom", "Expect": ""},
            timeout=60,
        )
        if resp.status_code != 200:
            print(f"{str(f):50} FAILED {resp.status_code} {resp.text[:80]}")
            failed += 1
            continue
        body = resp.json()
        print(f"{str(f):50} {body['ParentStudy']:45} {body['ID']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
