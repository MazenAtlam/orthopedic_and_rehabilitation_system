"""Builds in-memory DICOM files for tests (same tag rules as the A4 wrapper)."""

from __future__ import annotations

import io
from typing import Any

import numpy as np
import numpy.typing as npt
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import UID, ExplicitVRLittleEndian, generate_uid

STUDY_ID = "11111111-22222222-33333333-44444444-55555555"
INSTANCE_ID = "aaaaaaaa-bbbbbbbb-cccccccc-dddddddd-eeeeeeee"
INSTANCE_ID_2 = "aaaaaaaa-bbbbbbbb-cccccccc-dddddddd-ffffffff"
PATIENT_NAME = "DOE^JANE"
PATIENT_ID = "MRN-998877"


def gradient(width: int = 160, height: int = 120) -> npt.NDArray[np.uint8]:
    row = np.linspace(0, 255, width, dtype=np.float64)
    img = np.tile(row, (height, 1))
    img[height // 3 : height // 2, :] = 200
    return np.rint(img).astype(np.uint8)


def make_dataset(
    pixels: npt.NDArray[Any] | None = None,
    *,
    modality: str = "DX",
    photometric: str = "MONOCHROME2",
    bits_stored: int | None = None,
    identified: bool = True,
    **extra: Any,
) -> Dataset:
    px = gradient() if pixels is None else pixels
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = UID("1.2.840.10008.5.1.4.1.1.1.1")
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = generate_uid()
    ds.SeriesInstanceUID = generate_uid()
    ds.Modality = modality
    if identified:
        ds.PatientName = PATIENT_NAME
        ds.PatientID = PATIENT_ID
        ds.PatientBirthDate = "19800101"
        ds.InstitutionName = "General Hospital"
        ds.ReferringPhysicianName = "SMITH^JOHN"
        ds.AccessionNumber = "A123"
        ds.StudyDate = "20261201"
        ds.add_new(0x00091010, "LO", "private vendor value")
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = photometric
    ds.Rows, ds.Columns = int(px.shape[0]), int(px.shape[1])
    ds.BitsAllocated = 8 if px.dtype == np.uint8 else 16
    ds.BitsStored = bits_stored or ds.BitsAllocated
    ds.HighBit = ds.BitsStored - 1
    ds.PixelRepresentation = 1 if px.dtype == np.int16 else 0
    ds.PixelData = np.ascontiguousarray(px).tobytes()
    for key, value in extra.items():
        setattr(ds, key, value)
    return ds


def to_bytes(ds: Dataset) -> bytes:
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


def make_dicom_bytes(pixels: npt.NDArray[Any] | None = None, **kwargs: Any) -> bytes:
    return to_bytes(make_dataset(pixels, **kwargs))
