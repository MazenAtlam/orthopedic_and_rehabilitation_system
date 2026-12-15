"""Modality simulator: RIS worklist → MWL → acquisition (MPPS) → PACS.

Demonstrates lecture 4 items 4.30-4.37 without real scanner hardware:

* ``serve-mwl``  runs a DICOM Modality Worklist SCP (C-FIND) backed by the HCIS
  RIS worklist, so any DICOM modality can query its scheduled procedures.
* ``worklist``   queries an MWL SCP with C-FIND, like a scanner console does.
* ``acquire``    performs one scheduled step: reports "in progress" (the MPPS
  N-CREATE equivalent), generates a synthetic series stamped with the order's
  AccessionNumber / MRN, stores it in PACS through HCIS (the PACS broker then
  completes the order) and optionally also by DIMSE C-STORE to Orthanc.
* ``echo`` / ``find``  C-ECHO and study-level C-FIND against Orthanc.

Images are synthetic phantoms (backend/scripts/make_demo_dicom.py): never patient data.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from pydicom import dcmread
from pydicom.dataset import Dataset
from pynetdicom import AE, evt
from pynetdicom.sop_class import (
    CTImageStorage,
    DigitalXRayImageStorageForPresentation,
    MRImageStorage,
    ModalityWorklistInformationFind,
    StudyRootQueryRetrieveInformationModelFind,
    Verification,
)

BACKEND = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

STATION_AET = "MODSIM"
MWL_AET = "HCIS_MWL"


# ---------------------------------------------------------------- HCIS REST client


class HcisClient:
    """Minimal JSON client for the HCIS API (stdlib only)."""

    def __init__(self, base: str, email: str, password: str) -> None:
        self.base = base.rstrip("/")
        reply = self._call(
            "POST", "/auth/login", {"email": email, "password": password}
        )
        self.token = reply["access_token"]

    def _call(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        raw: bytes | None = None,
        content_type: str = "application/json",
    ) -> Any:
        data = (
            raw
            if raw is not None
            else (json.dumps(body).encode() if body is not None else None)
        )
        request = urllib.request.Request(self.base + path, data=data, method=method)
        request.add_header("Content-Type", content_type)
        if getattr(self, "token", None):
            request.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(
            request, timeout=60
        ) as response:  # noqa: S310 (configured URL)
            text = response.read()
        return json.loads(text) if text else None

    def worklist(self) -> list[dict[str, Any]]:
        return self._call("GET", "/orders?category=imaging&status=scheduled,arrived")

    def order(self, order_id: int) -> dict[str, Any]:
        return self._call("GET", f"/orders/{order_id}")

    def set_status(self, order_id: int, status: str) -> dict[str, Any]:
        return self._call("POST", f"/orders/{order_id}/status", {"status": status})

    def upload(self, patient_id: int, files: list[bytes]) -> dict[str, Any]:
        boundary = uuid.uuid4().hex
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="patient_id"\r\n\r\n{patient_id}\r\n'.encode()
        ]
        for i, blob in enumerate(files):
            head = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="slice{i}.dcm"\r\nContent-Type: application/dicom\r\n\r\n'
            parts.append(head.encode() + blob + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        return self._call(
            "POST",
            "/scans",
            raw=b"".join(parts),
            content_type=f"multipart/form-data; boundary={boundary}",
        )


# ---------------------------------------------------------------- DICOM mapping


def _dicom_dt(value: str | None) -> tuple[str, str]:
    if not value:
        return "", ""
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment.strftime("%Y%m%d"), moment.strftime("%H%M%S")


def mwl_item(order: dict[str, Any], station: str = STATION_AET) -> Dataset:
    """Map one RIS order to a Modality Worklist item (Scheduled Procedure Step)."""
    date, time = _dicom_dt(order.get("scheduled_at"))
    ds = Dataset()
    ds.PatientName = (order.get("patient_name") or "").replace(" ", "^", 1)
    ds.PatientID = order.get("mrn") or f"P{order['patient_id']:06d}"
    ds.AccessionNumber = order.get("accession_number") or ""
    ds.RequestedProcedureID = f"ORD{order['order_id']}"
    ds.RequestedProcedureDescription = order.get("display", "")
    ds.ReferringPhysicianName = (order.get("ordered_by_name") or "").replace(
        " ", "^", 1
    )
    ds.ReasonForTheRequestedProcedure = (order.get("indication") or "")[:64]
    ds.RequestedProcedurePriority = {"stat": "STAT", "urgent": "HIGH"}.get(
        order.get("priority", ""), "ROUTINE"
    )
    code = Dataset()
    code.CodeValue = order.get("code", "")
    code.CodingSchemeDesignator = "LN"
    code.CodeMeaning = order.get("display", "")[:64]
    ds.RequestedProcedureCodeSequence = [code]
    step = Dataset()
    step.Modality = order.get("modality") or "OT"
    step.ScheduledStationAETitle = station
    step.ScheduledStationName = order.get("device") or ""
    step.ScheduledProcedureStepStartDate = date
    step.ScheduledProcedureStepStartTime = time
    step.ScheduledProcedureStepID = f"SPS{order['order_id']}"
    step.ScheduledProcedureStepDescription = order.get("display", "")[:64]
    step.ScheduledPerformingPhysicianName = (
        order.get("radiologist_name") or ""
    ).replace(" ", "^", 1)
    step.ScheduledProcedureStepStatus = (
        "SCHEDULED" if order.get("status") == "scheduled" else "ARRIVED"
    )
    ds.ScheduledProcedureStepSequence = [step]
    return ds


def matches(item: Dataset, query: Dataset) -> bool:
    """Single-value and wildcard matching on the keys a console usually sends."""

    def ok(have: str, want: str) -> bool:
        if not want or want == "*":
            return True
        if want.endswith("*"):
            return have.startswith(want[:-1])
        return have == want

    for key in ("PatientID", "AccessionNumber"):
        if key in query and not ok(str(item.get(key, "")), str(query.get(key, ""))):
            return False
    step_query = query.get("ScheduledProcedureStepSequence")
    if step_query:
        want, have = step_query[0], item.ScheduledProcedureStepSequence[0]
        for key in ("Modality", "ScheduledStationAETitle"):
            if key in want and not ok(str(have.get(key, "")), str(want.get(key, ""))):
                return False
        wanted_date = str(want.get("ScheduledProcedureStepStartDate", ""))
        if wanted_date and "-" in wanted_date:
            low, _, high = wanted_date.partition("-")
            day = str(have.get("ScheduledProcedureStepStartDate", ""))
            if (low and day < low) or (high and day > high):
                return False
        elif (
            wanted_date
            and str(have.get("ScheduledProcedureStepStartDate", "")) != wanted_date
        ):
            return False
    return True


def stamp(files: Iterable[bytes], order: dict[str, Any]) -> list[bytes]:
    """Write the RIS identifiers into each image so the PACS broker can match them."""
    out = []
    for blob in files:
        ds = dcmread(BytesIO(blob))
        ds.AccessionNumber = order.get("accession_number") or ""
        ds.PatientID = order.get("mrn") or ds.PatientID
        ds.PatientName = (order.get("patient_name") or "").replace(" ", "^", 1)
        ds.StudyDescription = order.get("display", "")[:64]
        ds.RequestedProcedureDescription = order.get("display", "")[:64]
        ds.ReferringPhysicianName = (order.get("ordered_by_name") or "").replace(
            " ", "^", 1
        )
        ds.StationName = (order.get("device") or STATION_AET)[:16]
        buffer = BytesIO()
        ds.save_as(buffer, enforce_file_format=True)
        out.append(buffer.getvalue())
    return out


# ---------------------------------------------------------------- DIMSE


def mwl_server(
    source: Callable[[], list[dict[str, Any]]],
    port: int,
    aet: str = MWL_AET,
    *,
    block: bool = False,
) -> Any:
    """Start a Modality Worklist SCP whose items come from ``source()``."""

    def on_find(event: Any) -> Iterator[tuple[int, Dataset | None]]:
        query = event.identifier
        for order in source():
            if event.is_cancelled:
                yield 0xFE00, None
                return
            item = mwl_item(order)
            if matches(item, query):
                yield 0xFF00, item
        yield 0x0000, None

    ae = AE(ae_title=aet)
    ae.add_supported_context(ModalityWorklistInformationFind)
    ae.add_supported_context(Verification)
    return ae.start_server(
        ("127.0.0.1", port), block=block, evt_handlers=[(evt.EVT_C_FIND, on_find)]
    )


def query_worklist(
    host: str, port: int, *, modality: str = "", called: str = MWL_AET
) -> list[Dataset]:
    ae = AE(ae_title=STATION_AET)
    ae.add_requested_context(ModalityWorklistInformationFind)
    query = Dataset()
    query.PatientName = ""
    query.PatientID = ""
    query.AccessionNumber = ""
    query.RequestedProcedureDescription = ""
    step = Dataset()
    step.Modality = modality
    step.ScheduledStationAETitle = ""
    step.ScheduledProcedureStepStartDate = ""
    step.ScheduledProcedureStepStartTime = ""
    query.ScheduledProcedureStepSequence = [step]
    assoc = ae.associate(host, port, ae_title=called)
    if not assoc.is_established:
        raise ConnectionError(f"No association with {called} at {host}:{port}")
    try:
        return [
            ds
            for status, ds in assoc.send_c_find(query, ModalityWorklistInformationFind)
            if status and status.Status in (0xFF00, 0xFF01) and ds is not None
        ]
    finally:
        assoc.release()


def c_echo(host: str, port: int, called: str = "ORTHANC") -> int:
    ae = AE(ae_title=STATION_AET)
    ae.add_requested_context(Verification)
    assoc = ae.associate(host, port, ae_title=called)
    if not assoc.is_established:
        raise ConnectionError(f"No association with {called} at {host}:{port}")
    try:
        return int(assoc.send_c_echo().Status)
    finally:
        assoc.release()


def c_store(
    files: list[bytes], host: str, port: int, called: str = "ORTHANC"
) -> list[int]:
    ae = AE(ae_title=STATION_AET)
    for context in (
        CTImageStorage,
        MRImageStorage,
        DigitalXRayImageStorageForPresentation,
    ):
        ae.add_requested_context(context)
    assoc = ae.associate(host, port, ae_title=called)
    if not assoc.is_established:
        raise ConnectionError(f"No association with {called} at {host}:{port}")
    try:
        return [
            int(assoc.send_c_store(dcmread(BytesIO(blob))).Status) for blob in files
        ]
    finally:
        assoc.release()


def c_find_studies(
    host: str, port: int, accession: str = "", called: str = "ORTHANC"
) -> list[Dataset]:
    ae = AE(ae_title=STATION_AET)
    ae.add_requested_context(StudyRootQueryRetrieveInformationModelFind)
    query = Dataset()
    query.QueryRetrieveLevel = "STUDY"
    query.AccessionNumber = accession
    query.PatientID = ""
    query.StudyInstanceUID = ""
    query.StudyDate = ""
    query.ModalitiesInStudy = ""
    assoc = ae.associate(host, port, ae_title=called)
    if not assoc.is_established:
        raise ConnectionError(f"No association with {called} at {host}:{port}")
    try:
        return [
            ds
            for status, ds in assoc.send_c_find(
                query, StudyRootQueryRetrieveInformationModelFind
            )
            if status and status.Status in (0xFF00, 0xFF01) and ds is not None
        ]
    finally:
        assoc.release()


# ---------------------------------------------------------------- workflow


def acquire(
    client: HcisClient, order_id: int, *, slices: int, dimse: tuple[str, int] | None
) -> dict[str, Any]:
    from scripts.make_demo_dicom import build_series

    order = client.order(order_id)
    if order["status"] == "scheduled":
        order = client.set_status(order_id, "arrived")
    if order["status"] == "arrived":
        order = client.set_status(
            order_id, "in_progress"
        )  # MPPS N-CREATE "IN PROGRESS"
        print(
            f"MPPS  IN PROGRESS  {order['accession_number']}  ({order['technologist_name']})"
        )
    modality = order.get("modality") or "CT"
    files = stamp(
        build_series(
            slices, 64, modality="MR" if modality == "MR" else "CT", fracture="acute"
        ),
        order,
    )
    if dimse:
        statuses = c_store(files, *dimse)
        print(
            f"C-STORE to Orthanc: {len(statuses)} instances, statuses {sorted(set(statuses))}"
        )
    scan = client.upload(order["patient_id"], files)
    after = client.order(order_id)
    print(
        f"MPPS  COMPLETED    {after['accession_number']}  -> order {after['status']}, study #{scan['scan_id']}"
    )
    return after


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="modsim", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument(
        "--api", default=os.environ.get("HCIS_API", "http://127.0.0.1:5000/api/v1")
    )
    parser.add_argument(
        "--email", default=os.environ.get("MODSIM_EMAIL", "radiologist1@hcis.test")
    )
    parser.add_argument("--password", default=os.environ.get("MODSIM_PASSWORD", ""))
    parser.add_argument(
        "--orthanc-host", default=os.environ.get("ORTHANC_DICOM_HOST", "127.0.0.1")
    )
    parser.add_argument(
        "--orthanc-port",
        type=int,
        default=int(os.environ.get("ORTHANC_DICOM_PORT", "4242")),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve-mwl", help="Modality Worklist SCP backed by the RIS")
    serve.add_argument("--port", type=int, default=11112)
    wl = sub.add_parser("worklist", help="C-FIND the worklist like a scanner console")
    wl.add_argument("--port", type=int, default=11112)
    wl.add_argument("--modality", default="")
    acq = sub.add_parser("acquire", help="perform one scheduled procedure step")
    acq.add_argument("order_id", type=int)
    acq.add_argument("--slices", type=int, default=24)
    acq.add_argument("--dimse", action="store_true", help="also C-STORE to Orthanc")
    sub.add_parser("echo", help="C-ECHO Orthanc")
    find = sub.add_parser("find", help="study-level C-FIND in Orthanc")
    find.add_argument("--accession", default="")
    args = parser.parse_args(argv)
    orthanc = (args.orthanc_host, args.orthanc_port)

    if args.command == "echo":
        print(f"C-ECHO status 0x{c_echo(*orthanc):04X}")
    elif args.command == "find":
        for ds in c_find_studies(*orthanc, accession=args.accession):
            print(
                ds.get("AccessionNumber", ""),
                ds.get("PatientID", ""),
                ds.get("StudyDate", ""),
                ds.get("ModalitiesInStudy", ""),
            )
    elif args.command == "worklist":
        for ds in query_worklist("127.0.0.1", args.port, modality=args.modality):
            step = ds.ScheduledProcedureStepSequence[0]
            print(
                f"{ds.AccessionNumber:15} {ds.PatientID:12} {step.Modality:3} {step.ScheduledProcedureStepStartDate} {ds.RequestedProcedureDescription}"
            )
    else:
        if not args.password:
            parser.error("set MODSIM_PASSWORD (or --password) for the HCIS account")
        client = HcisClient(args.api, args.email, args.password)
        if args.command == "serve-mwl":
            print(
                f"MWL SCP {MWL_AET} listening on 127.0.0.1:{args.port} (Ctrl+C to stop)"
            )
            mwl_server(client.worklist, args.port, block=True)
        else:
            acquire(
                client,
                args.order_id,
                slices=args.slices,
                dimse=orthanc if args.dimse else None,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
