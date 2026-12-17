"""Read, validate and preprocess the anonymized DICOM (plan B5 steps 4 and 5).

Preprocessing, in order:
  1. Modality LUT (Rescale Slope/Intercept or Modality LUT Sequence).
  2. VOI: VOI LUT Sequence if present, else Window Center/Width (DICOM
     PS3.3 C.11.2.1.2: LINEAR, LINEAR_EXACT, SIGMOID), mapped straight to 0..255.
  3. Scale to 8-bit. Values that are already integers in 0..255 are kept as is,
     so an 8-bit wrapper-made DICOM (A4) gives exactly the PNG pixels used in
     evaluation (parity, A8). Anything else is min-max scaled to 0..255.
  4. Invert if MONOCHROME1.
  5. Replicate to 3 channels.
No denoising, sharpening or normalization here; the fuzzy model (fuzzy_model.py)
does its own resize and smoothing.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt
import pydicom
from pydicom.dataset import Dataset
from pydicom.errors import InvalidDicomError
from pydicom.pixels.processing import apply_modality_lut, apply_voi_lut

from app.errors import UnsupportedImage

ALLOWED_MODALITIES = frozenset({"CR", "DX", "DR", "RG", "CT", "MR"})
ALLOWED_PHOTOMETRIC = frozenset({"MONOCHROME1", "MONOCHROME2"})

UInt8Array = npt.NDArray[np.uint8]
FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True)
class PreparedImage:
    rgb: UInt8Array  # H x W x 3, uint8, C-contiguous
    width: int
    height: int


def read_dicom(data: bytes) -> Dataset:
    try:
        ds = pydicom.dcmread(io.BytesIO(data), force=False)
    except InvalidDicomError as exc:
        raise UnsupportedImage("The file is not a DICOM file") from exc
    except Exception as exc:  # truncated or corrupt files raise many types
        raise UnsupportedImage("The DICOM file could not be read") from exc
    return ds


def validate(ds: Dataset) -> None:
    modality = str(ds.get("Modality", "")).upper()
    if modality not in ALLOWED_MODALITIES:
        shown = modality if modality.isalnum() and len(modality) <= 4 else "unknown"
        raise UnsupportedImage(
            f"Unsupported modality '{shown}': "
            "only radiographs (CR/DX), CT and MR are supported"
        )
    if "PixelData" not in ds:
        raise UnsupportedImage("The DICOM file has no pixel data")
    try:
        frames = int(ds.get("NumberOfFrames", 1) or 1)
    except (TypeError, ValueError) as exc:
        raise UnsupportedImage("Invalid Number of Frames") from exc
    if frames != 1:
        raise UnsupportedImage("Multi-frame images are not supported")
    if int(ds.get("SamplesPerPixel", 1)) != 1:
        raise UnsupportedImage("Only single-channel (grayscale) images are supported")
    photometric = str(ds.get("PhotometricInterpretation", "")).upper()
    if photometric not in ALLOWED_PHOTOMETRIC:
        raise UnsupportedImage(
            "Only MONOCHROME1 and MONOCHROME2 photometric interpretations are supported"
        )


def preprocess(ds: Dataset) -> PreparedImage:
    try:
        stored = ds.pixel_array
    except Exception as exc:  # missing decoder, corrupt stream, bad header
        ts = getattr(getattr(ds, "file_meta", None), "TransferSyntaxUID", None)
        name = getattr(ts, "name", None) or "unknown transfer syntax"
        raise UnsupportedImage(f"Pixel data could not be decoded ({name})") from exc
    if stored.ndim != 2 or stored.shape[0] < 1 or stored.shape[1] < 1:
        raise UnsupportedImage("Expected a single 2-D grayscale image")

    values = apply_modality_lut(stored, ds)
    img8 = _apply_voi_to_uint8(np.asarray(values), ds)

    if str(ds.PhotometricInterpretation).upper() == "MONOCHROME1":
        img8 = np.subtract(255, img8, dtype=np.uint8)

    rgb = np.ascontiguousarray(np.repeat(img8[:, :, None], 3, axis=2))
    height, width = img8.shape
    return PreparedImage(rgb=rgb, width=int(width), height=int(height))


def _apply_voi_to_uint8(values: npt.NDArray[np.generic], ds: Dataset) -> UInt8Array:
    if "VOILUTSequence" in ds and len(ds.VOILUTSequence) > 0:
        out = np.asarray(apply_voi_lut(values, ds, index=0, prefer_lut=True))
        bits = int(ds.VOILUTSequence[0].LUTDescriptor[2])
        return _scale_range(out.astype(np.float64), 0.0, float(2**bits - 1))

    window = _window(ds)
    if window is not None:
        center, width, function = window
        return _windowing(values.astype(np.float64), center, width, function)

    return to_uint8(values)


def _window(ds: Dataset) -> tuple[float, float, str] | None:
    if "WindowCenter" not in ds or "WindowWidth" not in ds:
        return None
    try:
        center = float(_first(ds.WindowCenter))
        width = float(_first(ds.WindowWidth))
    except (TypeError, ValueError):
        return None
    function = str(ds.get("VOILUTFunction", "LINEAR") or "LINEAR").upper()
    if function not in ("LINEAR", "LINEAR_EXACT", "SIGMOID"):
        function = "LINEAR"
    # PS3.3: width >= 1 for LINEAR, width > 0 otherwise. An invalid window is
    # ignored and the image falls back to min-max scaling.
    if (function == "LINEAR" and width < 1.0) or width <= 0.0:
        return None
    return center, width, function


def _first(value: Any) -> Any:
    if isinstance(value, (list, tuple)) or type(value).__name__ == "MultiValue":
        return list(value)[0]
    return value


def _windowing(x: FloatArray, center: float, width: float, function: str) -> UInt8Array:
    """DICOM PS3.3 C.11.2.1.2 with y_min = 0 and y_max = 255."""
    if function == "LINEAR_EXACT":
        y = ((x - center) / width + 0.5) * 255.0
    elif function == "SIGMOID":
        y = 255.0 / (1.0 + np.exp(-4.0 * (x - center) / width))
    elif width == 1.0:
        y = np.where(x <= center - 0.5, 0.0, 255.0)
    else:
        y = ((x - (center - 0.5)) / (width - 1.0) + 0.5) * 255.0
    return np.clip(np.rint(y), 0, 255).astype(np.uint8)


def to_uint8(values: npt.NDArray[np.generic]) -> UInt8Array:
    """Keep 0..255 integer data unchanged, otherwise min-max scale to 0..255."""
    if values.dtype == np.uint8:
        return values.astype(np.uint8, copy=False)
    as_float = values.astype(np.float64)
    lo, hi = float(as_float.min()), float(as_float.max())
    if lo >= 0.0 and hi <= 255.0 and np.array_equal(as_float, np.rint(as_float)):
        return as_float.astype(np.uint8)
    return _scale_range(as_float, lo, hi)


def _scale_range(x: FloatArray, lo: float, hi: float) -> UInt8Array:
    if hi <= lo:
        return np.zeros(x.shape, dtype=np.uint8)
    y = (x - lo) * (255.0 / (hi - lo))
    return np.clip(np.rint(y), 0, 255).astype(np.uint8)
