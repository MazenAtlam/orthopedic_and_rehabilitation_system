"""Generate a small synthetic knee CT series for demos and tests.

The images are geometric phantoms (two cylinders for the femur and tibia in
soft tissue), not patient data. A volume of slices lets the OHIF viewer show
MPR and 3D views and gives the CDSS service an image to analyze.

Usage:
    python -m scripts.make_demo_dicom --out ./demo_dicom --slices 40
"""

from __future__ import annotations

import argparse
from datetime import date
from io import BytesIO
from pathlib import Path

import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid


def _slice_pixels(index: int, slices: int, size: int) -> np.ndarray:
    """Return one slice in Hounsfield units (air, soft tissue and two bones)."""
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
) -> list[bytes]:
    """Return encoded DICOM files (one per slice) for one synthetic CT series."""
    study_uid = study_uid or generate_uid()
    series_uid = generate_uid()
    frame_uid = generate_uid()
    today = date.today().strftime("%Y%m%d")
    files: list[bytes] = []
    for index in range(slices):
        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID = CTImageStorage
        meta.MediaStorageSOPInstanceUID = generate_uid()
        meta.TransferSyntaxUID = ExplicitVRLittleEndian

        ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
        ds.SOPClassUID = CTImageStorage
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
        ds.StudyDescription = "Synthetic knee phantom (demo, not patient data)"
        ds.Modality = "CT"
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
        ds.WindowCenter = 300
        ds.WindowWidth = 2000
        ds.PixelData = _slice_pixels(index, slices, size).tobytes()

        buffer = BytesIO()
        ds.save_as(buffer, enforce_file_format=True)
        files.append(buffer.getvalue())
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("demo_dicom"))
    parser.add_argument("--slices", type=int, default=40)
    parser.add_argument("--size", type=int, default=128)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for index, payload in enumerate(build_series(args.slices, args.size), start=1):
        (args.out / f"slice_{index:03d}.dcm").write_bytes(payload)
    print(f"Wrote {args.slices} synthetic CT slices to {args.out}")


if __name__ == "__main__":
    main()
