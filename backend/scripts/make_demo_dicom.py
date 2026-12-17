"""Generate a small synthetic knee CT series for demos and tests.

The images are geometric phantoms (two cylinders for the femur and tibia in
soft tissue), not patient data. A volume of slices lets the OHIF viewer and
the image lab show MPR and 3D views and gives the CDSS service an image to analyze.

``--set comparison`` writes three studies for the same demo patient, for the
side-by-side comparison (SB3): a baseline CT with a femoral shaft fracture line,
a six-week follow-up CT where the gap has filled with callus, and an MR-style
series of the same knee (different modality, bright marrow, dark cortex).

Usage:
    python -m scripts.make_demo_dicom --out ./demo_dicom --slices 40
    python -m scripts.make_demo_dicom --out ./demo_dicom --set comparison
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import (
    CTImageStorage,
    ExplicitVRLittleEndian,
    MRImageStorage,
    generate_uid,
)


def _slice_pixels(
    index: int, slices: int, size: int, *, fracture: str = "none", modality: str = "CT"
) -> np.ndarray:
    """Return one slice in Hounsfield units (air, soft tissue and two bones).

    ``fracture`` is "none", "acute" (a dark gap across the femoral shaft) or
    "healing" (the gap partly filled with lower-density callus). For "MR" the
    values are MR-like signal intensities instead of HU.
    """
    yy, xx = np.mgrid[0:size, 0:size]
    centre = size / 2
    hu = np.full((size, size), -1000, dtype=np.int16)
    leg = (xx - centre) ** 2 + (yy - centre) ** 2 <= (size * 0.42) ** 2
    hu[leg] = 40
    # Femur in the upper half of the volume, tibia in the lower half, with a gap
    # (the joint space) in the middle slices.
    position = index / max(1, slices - 1)
    if position < 0.45 or position > 0.55:
        radius = size * (0.16 if position < 0.45 else 0.14)
        bone = (xx - centre) ** 2 + (yy - centre) ** 2 <= radius**2
        marrow = (xx - centre) ** 2 + (yy - centre) ** 2 <= (radius * 0.55) ** 2
        hu[bone] = 1200
        hu[marrow] = 300
        # Oblique fracture line through the femoral shaft (upper part of the volume).
        if fracture != "none" and 0.2 <= position <= 0.3:
            offset = (position - 0.25) * size * 1.2
            line = np.abs((yy - centre) - (xx - centre) * 0.4 - offset) <= size * 0.02
            hu[bone & line] = -50 if fracture == "acute" else 500
    if modality == "MR":
        # Rough T1-like look: fat/marrow bright, cortex and air dark, muscle grey.
        mr = np.zeros_like(hu, dtype=np.int16)
        mr[hu > -500] = 350
        mr[hu >= 1000] = 40
        mr[(hu >= 200) & (hu < 1000)] = 900
        mr[(hu > -500) & (hu < 0)] = 120
        hu = mr
    rng = np.random.default_rng(index)
    noise = rng.normal(0, 12, size=(size, size)).astype(np.int16)
    return (hu + noise).astype(np.int16)


def build_series(
    slices: int = 40,
    size: int = 128,
    *,
    study_uid: str | None = None,
    patient_name: str = "Demo^Phantom",
    patient_id: str = "DEMO-0001",
    study_date: date | None = None,
    modality: str = "CT",
    fracture: str = "none",
    description: str = "Synthetic knee phantom (demo, not patient data)",
) -> list[bytes]:
    """Return encoded DICOM files (one per slice) for one synthetic CT or MR series."""
    study_uid = study_uid or generate_uid()
    series_uid = generate_uid()
    frame_uid = generate_uid()
    today = (study_date or date.today()).strftime("%Y%m%d")
    sop_class = MRImageStorage if modality == "MR" else CTImageStorage
    files: list[bytes] = []
    for index in range(slices):
        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID = sop_class
        meta.MediaStorageSOPInstanceUID = generate_uid()
        meta.TransferSyntaxUID = ExplicitVRLittleEndian

        ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
        ds.SOPClassUID = sop_class
        ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
        ds.StudyInstanceUID = study_uid
        ds.SeriesInstanceUID = series_uid
        ds.FrameOfReferenceUID = frame_uid
        ds.PatientName = patient_name
        ds.PatientID = patient_id
        ds.PatientBirthDate = "19900101"
        ds.PatientSex = "O"
        ds.StudyDate = today
        ds.SeriesDate = today
        ds.StudyDescription = description
        ds.Modality = modality
        ds.BodyPartExamined = "KNEE"
        ds.SeriesNumber = 1
        ds.InstanceNumber = index + 1
        ds.ImagePositionPatient = [0.0, 0.0, float(index) * 2.0]
        ds.ImageOrientationPatient = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0]
        ds.SliceThickness = 2.0
        ds.PixelSpacing = [1.0, 1.0]
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.Rows = size
        ds.Columns = size
        ds.BitsAllocated = 16
        ds.BitsStored = 16
        ds.HighBit = 15
        ds.PixelRepresentation = 1
        ds.RescaleIntercept = 0
        ds.RescaleSlope = 1
        ds.WindowCenter = 450 if modality == "MR" else 300
        ds.WindowWidth = 1000 if modality == "MR" else 2000
        ds.PixelData = _slice_pixels(
            index, slices, size, fracture=fracture, modality=modality
        ).tobytes()

        buffer = BytesIO()
        ds.save_as(buffer, enforce_file_format=True)
        files.append(buffer.getvalue())
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("demo_dicom"))
    parser.add_argument("--slices", type=int, default=40)
    parser.add_argument("--size", type=int, default=128)
    parser.add_argument("--set", choices=["single", "comparison"], default="single")
    args = parser.parse_args()
    if args.set == "single":
        _write(args.out, build_series(args.slices, args.size))
        print(f"Wrote {args.slices} synthetic CT slices to {args.out}")
        return
    baseline = date.today() - timedelta(weeks=6)
    studies = {
        "1_baseline_ct": dict(
            study_date=baseline,
            fracture="acute",
            description="Synthetic knee CT, baseline: femoral shaft fracture (demo)",
        ),
        "2_followup_ct_6_weeks": dict(
            study_date=date.today(),
            fracture="healing",
            description="Synthetic knee CT, 6-week follow-up: callus (demo)",
        ),
        "3_mr_same_knee": dict(
            study_date=date.today(),
            modality="MR",
            fracture="healing",
            description="Synthetic knee MR-style series (demo)",
        ),
    }
    for folder, options in studies.items():
        _write(args.out / folder, build_series(args.slices, args.size, **options))
    print(f"Wrote 3 comparison studies ({args.slices} slices each) under {args.out}")


def _write(folder: Path, files: list[bytes]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for index, payload in enumerate(files, start=1):
        (folder / f"slice_{index:03d}.dcm").write_bytes(payload)


if __name__ == "__main__":
    main()
