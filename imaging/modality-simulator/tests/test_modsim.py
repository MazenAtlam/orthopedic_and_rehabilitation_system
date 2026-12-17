"""DIMSE round trips against in-process SCPs (no Orthanc or HCIS needed)."""

from __future__ import annotations

import socket
import sys
from io import BytesIO
from pathlib import Path

from pydicom import dcmread
from pynetdicom import AE, evt
from pynetdicom.sop_class import CTImageStorage, Verification

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import modsim  # noqa: E402
from scripts.make_demo_dicom import build_series  # noqa: E402  (path added by modsim)

ORDER = {
    "order_id": 5,
    "patient_id": 1,
    "patient_name": "Nour Example",
    "mrn": "MRN0000001",
    "accession_number": "ACC2026000005",
    "code": "24816-1",
    "display": "CT Knee without contrast",
    "priority": "urgent",
    "status": "scheduled",
    "modality": "CT",
    "device": "CT-1",
    "scheduled_at": "2026-12-16T09:30:00+00:00",
    "ordered_by_name": "Demo Clinician",
    "radiologist_name": "Demo Radiologist",
    "indication": "Suspected plateau fracture",
}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_order_maps_to_a_worklist_item():
    item = modsim.mwl_item(ORDER)
    step = item.ScheduledProcedureStepSequence[0]
    assert item.AccessionNumber == "ACC2026000005" and item.PatientID == "MRN0000001"
    assert str(item.PatientName) == "Nour^Example"
    assert item.RequestedProcedureCodeSequence[0].CodingSchemeDesignator == "LN"
    assert item.RequestedProcedurePriority == "HIGH"
    assert (
        step.Modality,
        step.ScheduledProcedureStepStartDate,
        step.ScheduledProcedureStepStartTime,
    ) == ("CT", "20261216", "093000")


def test_mwl_c_find_filters_by_modality():
    port = free_port()
    mr = dict(ORDER, order_id=6, accession_number="ACC2026000006", modality="MR")
    server = modsim.mwl_server(lambda: [ORDER, mr], port)
    try:
        everything = modsim.query_worklist("127.0.0.1", port)
        ct_only = modsim.query_worklist("127.0.0.1", port, modality="CT")
    finally:
        server.shutdown()
    assert {ds.AccessionNumber for ds in everything} == {
        "ACC2026000005",
        "ACC2026000006",
    }
    assert [ds.AccessionNumber for ds in ct_only] == ["ACC2026000005"]


def test_stamped_images_reach_a_storage_scp_with_the_accession_number():
    received = []

    def on_store(event):
        received.append(event.dataset)
        return 0x0000

    port = free_port()
    ae = AE(ae_title="ORTHANC")
    ae.add_supported_context(CTImageStorage)
    ae.add_supported_context(Verification)
    server = ae.start_server(
        ("127.0.0.1", port), block=False, evt_handlers=[(evt.EVT_C_STORE, on_store)]
    )
    try:
        assert modsim.c_echo("127.0.0.1", port) == 0
        files = modsim.stamp(build_series(3, 16), ORDER)
        assert modsim.c_store(files, "127.0.0.1", port) == [0, 0, 0]
    finally:
        server.shutdown()
    assert len(received) == 3
    assert {ds.AccessionNumber for ds in received} == {"ACC2026000005"}
    assert {ds.PatientID for ds in received} == {"MRN0000001"}
    assert dcmread(BytesIO(files[0])).StationName == "CT-1"
