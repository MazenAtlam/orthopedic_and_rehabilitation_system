"""Image lab support: build a study's volume from Orthanc (S1.29-S1.42, 4.27-4.28).

One study is read from the PACS once, sorted by patient position, converted to
real-world values (Hounsfield units for CT via RescaleSlope/Intercept) and
cached in memory. The browser receives:

* ``describe()``: the Patient -> Study -> Series -> Instance hierarchy, key
  DICOM metadata, voxel spacing in mm and default window/level;
* ``encode()``: the voxel grid as little-endian int16 (or uint16 with a
  scale/offset), downsampled so it fits comfortably in a browser;
* ``quality_report()``: DICOM quality checks (bonus B2.6).

MPR reslicing, window/level, filters, measurements and 3D rendering then run
client-side on that grid. The original DICOM in Orthanc is never modified, and
the CDSS always analyses the original (F20 rule 1).
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

import numpy as np
import pydicom
from pydicom.dataset import Dataset

from app.errors import ApiError
from app.services.pacs import PacsClient

MAX_VOXELS = 8_000_000  # about 16 MB as int16
MAX_IN_PLANE = 512
_CACHE_SIZE = 4


@dataclass
class _Instance:
    dataset: Dataset
    pixels: np.ndarray  # float32, real-world values
    position: tuple[float, float, float] | None
    instance_number: int


@dataclass
class Volume:
    """A study's main series as a (z, y, x) float32 grid with spacing in mm."""

    voxels: np.ndarray
    spacing: tuple[float, float, float]  # (z, y, x) mm
    modality: str
    meta: dict[str, Any]
    qc: dict[str, Any] = field(default_factory=dict)


def _text(ds: Dataset, keyword: str) -> str | None:
    value = ds.get(keyword)
    if value is None or value == "":
        return None
    text = str(value).strip()
    return text[:200] or None


def _number(ds: Dataset, keyword: str) -> float | None:
    value = ds.get(keyword)
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (list, tuple, pydicom.multival.MultiValue)):
            value = value[0]
        return float(value)
    except (TypeError, ValueError):
        return None


def _decode(payload: bytes) -> _Instance:
    try:
        ds = pydicom.dcmread(BytesIO(payload), force=False)
        raw = ds.pixel_array
    except Exception as exc:  # pydicom raises many types for bad files
        raise ApiError(
            422, "invalid_dicom", "A study image could not be decoded."
        ) from exc
    if raw.ndim == 3 and getattr(ds, "SamplesPerPixel", 1) == 3:
        raw = raw.mean(axis=2)  # colour secondary capture: show luminance
    if raw.ndim != 2:
        raise ApiError(
            422,
            "invalid_dicom",
            "Multi-frame images are not supported in the image lab.",
        )
    slope = _number(ds, "RescaleSlope") or 1.0
    intercept = _number(ds, "RescaleIntercept") or 0.0
    pixels = raw.astype(np.float32) * np.float32(slope) + np.float32(intercept)
    if _text(ds, "PhotometricInterpretation") == "MONOCHROME1":
        pixels = pixels.max() + pixels.min() - pixels  # show bone bright
    position = ds.get("ImagePositionPatient")
    pos = tuple(float(v) for v in position) if position and len(position) == 3 else None
    number = ds.get("InstanceNumber")
    try:
        instance_number = int(number) if number is not None else 0
    except (TypeError, ValueError):
        instance_number = 0
    return _Instance(ds, pixels, pos, instance_number)  # type: ignore[arg-type]


def _slice_normal(ds: Dataset) -> np.ndarray | None:
    orientation = ds.get("ImageOrientationPatient")
    if not orientation or len(orientation) != 6:
        return None
    row = np.array([float(v) for v in orientation[:3]])
    col = np.array([float(v) for v in orientation[3:]])
    normal = np.cross(row, col)
    norm = np.linalg.norm(normal)
    return normal / norm if norm else None


def _depth(normal: np.ndarray, instance: _Instance) -> float:
    assert instance.position is not None
    return float(np.dot(normal, instance.position))


def _quality(
    instances: list[_Instance], series_count: int, normal: np.ndarray | None
) -> dict[str, Any]:
    """DICOM quality control (bonus B2.6): problems a technologist should fix."""
    issues: list[dict[str, str]] = []
    first = instances[0].dataset
    if series_count > 1:
        issues.append(
            {
                "level": "info",
                "code": "multiple_series",
                "message": (
                    f"The study has {series_count} " "series; the largest one is shown."
                ),
            }
        )
    uids = [str(i.dataset.get("SOPInstanceUID", "")) for i in instances]
    if len(set(uids)) != len(uids):
        issues.append(
            {
                "level": "error",
                "code": "duplicate_instances",
                "message": "Some images share the same SOP Instance UID.",
            }
        )
    patient_ids = {str(i.dataset.get("PatientID", "")) for i in instances}
    if len(patient_ids) > 1:
        issues.append(
            {
                "level": "error",
                "code": "inconsistent_patient",
                "message": "Images carry different Patient IDs.",
            }
        )
    shapes = {i.pixels.shape for i in instances}
    if len(shapes) > 1:
        issues.append(
            {
                "level": "error",
                "code": "dimension_mismatch",
                "message": "Images in the series have different sizes.",
            }
        )
    if not first.get("PixelSpacing") and not first.get("ImagerPixelSpacing"):
        issues.append(
            {
                "level": "warning",
                "code": "no_pixel_spacing",
                "message": (
                    "No Pixel Spacing: measurements " "are shown in pixels, not mm."
                ),
            }
        )
    numbers = sorted(i.instance_number for i in instances if i.instance_number)
    if numbers and len(instances) > 1:
        missing = sorted(set(range(numbers[0], numbers[-1] + 1)) - set(numbers))
        if missing:
            issues.append(
                {
                    "level": "warning",
                    "code": "missing_slices",
                    "message": (
                        f"Instance numbers {missing[:10]} "
                        "are missing from the series."
                    ),
                }
            )
    if normal is not None and len(instances) > 2 and all(i.position for i in instances):
        depths = np.array([_depth(normal, i) for i in instances])
        gaps = np.diff(np.sort(depths))
        if gaps.size and gaps.min() > 0 and gaps.max() > 1.5 * np.median(gaps):
            issues.append(
                {
                    "level": "warning",
                    "code": "uneven_slice_gaps",
                    "message": (
                        "Slice positions have uneven " "gaps (possible missing slices)."
                    ),
                }
            )
        if gaps.size and np.isclose(gaps.min(), 0):
            issues.append(
                {
                    "level": "error",
                    "code": "duplicate_positions",
                    "message": "Two images have the same slice position.",
                }
            )
    return {
        "status": (
            "fail"
            if any(i["level"] == "error" for i in issues)
            else "warn" if any(i["level"] == "warning" for i in issues) else "pass"
        ),
        "issues": issues,
        "checked_instances": len(instances),
    }


def build_volume(pacs: PacsClient, orthanc_study_id: str) -> Volume:
    """Download the study and assemble the main series into a volume."""
    instance_ids = pacs.study_instance_ids(orthanc_study_id)
    if not instance_ids:
        raise ApiError(404, "not_found", "The study has no images in the PACS.")
    if len(instance_ids) > 1500:
        raise ApiError(422, "value", "The study is too large for the image lab.")
    decoded = [_decode(pacs.instance_file(iid)) for iid in instance_ids]

    series: dict[str, list[_Instance]] = {}
    for item in decoded:
        series.setdefault(str(item.dataset.get("SeriesInstanceUID", "")), []).append(
            item
        )
    main_uid, instances = max(series.items(), key=lambda kv: len(kv[1]))
    first = instances[0].dataset
    normal = _slice_normal(first)

    # Sort along the slice normal when positions exist; else by instance number.
    if normal is not None and all(i.position for i in instances):
        instances.sort(key=lambda i: float(_depth(normal, i)))
    else:
        instances.sort(key=lambda i: i.instance_number)
    qc = _quality(instances, len(series), normal)

    shape = instances[0].pixels.shape
    instances = [i for i in instances if i.pixels.shape == shape]
    voxels = np.stack([i.pixels for i in instances]).astype(np.float32)

    spacing_tag = first.get("PixelSpacing") or first.get("ImagerPixelSpacing")
    if spacing_tag and len(spacing_tag) == 2:
        row_mm, col_mm = float(spacing_tag[0]), float(spacing_tag[1])
        spacing_known = True
    else:
        row_mm = col_mm = 1.0
        spacing_known = False
    if len(instances) > 1 and normal is not None and all(i.position for i in instances):
        depths = [float(_depth(normal, i)) for i in instances]
        z_mm = float(np.median(np.diff(depths))) or 1.0
    else:
        z_mm = (
            _number(first, "SpacingBetweenSlices")
            or _number(first, "SliceThickness")
            or 1.0
        )

    # Downsample (nearest, integer strides) to fit the browser budget.
    sz = sy = sx = 1
    while voxels.shape[1] // sy > MAX_IN_PLANE:
        sy += 1
    while voxels.shape[2] // sx > MAX_IN_PLANE:
        sx += 1
    while (voxels.shape[0] // sz) * (voxels.shape[1] // sy) * (
        voxels.shape[2] // sx
    ) > MAX_VOXELS:
        sy += 1
        sx += 1
        if voxels.shape[0] // sz > 256:
            sz += 1
    voxels = np.ascontiguousarray(voxels[::sz, ::sy, ::sx])

    modality = _text(first, "Modality") or "OT"
    center = _number(first, "WindowCenter")
    width = _number(first, "WindowWidth")
    lo, hi = float(np.percentile(voxels, 1)), float(np.percentile(voxels, 99))
    if center is None or width is None or width <= 0:
        center, width = (lo + hi) / 2, max(1.0, hi - lo)

    meta = {
        "patient": {
            "patient_id": _text(first, "PatientID"),
            "patient_name": _text(first, "PatientName"),
            "sex": _text(first, "PatientSex"),
            "birth_date": _text(first, "PatientBirthDate"),
        },
        "study": {
            "study_uid": _text(first, "StudyInstanceUID"),
            "accession_number": _text(first, "AccessionNumber"),
            "study_date": _text(first, "StudyDate"),
            "description": _text(first, "StudyDescription"),
            "referring_physician": _text(first, "ReferringPhysicianName"),
            "series_count": len(series),
        },
        "series": [
            {
                "series_uid": uid,
                "modality": _text(items[0].dataset, "Modality"),
                "body_part": _text(items[0].dataset, "BodyPartExamined"),
                "description": _text(items[0].dataset, "SeriesDescription"),
                "series_number": _text(items[0].dataset, "SeriesNumber"),
                "instance_count": len(items),
                "shown": uid == main_uid,
            }
            for uid, items in series.items()
        ],
        "instances": [
            {
                "sop_instance_uid": _text(i.dataset, "SOPInstanceUID"),
                "instance_number": i.instance_number,
                "slice_location": _number(i.dataset, "SliceLocation"),
            }
            for i in instances[::sz]
        ][:2000],
        "equipment": {
            "manufacturer": _text(first, "Manufacturer"),
            "model": _text(first, "ManufacturerModelName"),
            "station": _text(first, "StationName"),
            "institution": _text(first, "InstitutionName"),
        },
        "acquisition": {
            "kvp": _number(first, "KVP"),
            "slice_thickness_mm": _number(first, "SliceThickness"),
            "rows": int(first.get("Rows", 0) or 0),
            "columns": int(first.get("Columns", 0) or 0),
            "bits_stored": int(first.get("BitsStored", 0) or 0),
            "photometric": _text(first, "PhotometricInterpretation"),
            "transfer_syntax": str(getattr(first.file_meta, "TransferSyntaxUID", ""))
            or None,
        },
    }
    meta["display"] = {
        "window_center": center,
        "window_width": width,
        "value_min": float(voxels.min()),
        "value_max": float(voxels.max()),
        "units": "HU" if modality == "CT" else "stored value",
        "spacing_known": spacing_known,
        "downsample": [sz, sy, sx],
    }
    return Volume(
        voxels=voxels,
        spacing=(z_mm * sz, row_mm * sy, col_mm * sx),
        modality=modality,
        meta=meta,
        qc=qc,
    )


class VolumeCache:
    """Small thread-safe LRU of built volumes, keyed by scan id."""

    def __init__(self, size: int = _CACHE_SIZE) -> None:
        self._items: OrderedDict[int, Volume] = OrderedDict()
        self._lock = threading.Lock()
        self._size = size

    def get(self, scan_id: int, loader: Any) -> Volume:
        with self._lock:
            if scan_id in self._items:
                self._items.move_to_end(scan_id)
                return self._items[scan_id]
        volume = loader()
        with self._lock:
            self._items[scan_id] = volume
            self._items.move_to_end(scan_id)
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return volume

    def drop(self, scan_id: int) -> None:
        with self._lock:
            self._items.pop(scan_id, None)


def describe(volume: Volume) -> dict[str, Any]:
    z, y, x = volume.voxels.shape
    encoding = _encoding(volume)
    return {
        "dimensions": {"slices": z, "rows": y, "columns": x},
        "spacing_mm": {
            "slice": volume.spacing[0],
            "row": volume.spacing[1],
            "column": volume.spacing[2],
        },
        "modality": volume.modality,
        "is_volume": z >= 3,
        "encoding": {
            "dtype": encoding[0],
            "scale": encoding[1],
            "offset": encoding[2],
            "order": "z,y,x little-endian",
        },
        **volume.meta,
    }


def _encoding(volume: Volume) -> tuple[str, float, float]:
    lo, hi = float(volume.voxels.min()), float(volume.voxels.max())
    if (
        lo >= -32768
        and hi <= 32767
        and np.allclose(volume.voxels, np.round(volume.voxels))
    ):
        return "int16", 1.0, 0.0
    scale = (hi - lo) / 65535 if hi > lo else 1.0
    return "uint16", scale, lo


def encode(volume: Volume) -> bytes:
    """Voxels as raw little-endian bytes; value = stored * scale + offset."""
    dtype, scale, offset = _encoding(volume)
    if dtype == "int16":
        return np.round(volume.voxels).astype("<i2").tobytes()
    stored = np.round((volume.voxels - offset) / scale)
    return np.clip(stored, 0, 65535).astype("<u2").tobytes()


def quality_report(volume: Volume) -> dict[str, Any]:
    return volume.qc
