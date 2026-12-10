"""F20 reference image enhancement (hand-over to Ahmed, plan section 6).

Exact reference definitions of the viewer's enhancement filters, so any
implementation (canvas/TypeScript, OHIF, Python) can be checked pixel by pixel.
DISPLAY ONLY: none of this ever feeds the AI. The CDSS service always analyzes
the original anonymized DICOM from Orthanc (plan B5, section 6).

Shared conventions (all filters):
  * Input and output: 8-bit grayscale (0..255), the image as displayed.
  * Borders: mirror without repeating the edge pixel ("reflect", the same as
    OpenCV BORDER_REFLECT_101): ... c b | a b c d | c b ...
  * Arithmetic in float64; one final rounding: floor(v + 0.5) (JavaScript
    Math.round for v >= 0), then clamp to 0..255. No rounding between passes.

Usage:
    python scripts/f20_reference_filters.py --out f20_references
    python scripts/f20_reference_filters.py --out f20_references --image my.png
Writes reference PNGs, test_vectors.json and parameters.json.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from PIL import Image

U8 = npt.NDArray[np.uint8]
F64 = npt.NDArray[np.float64]

PARAMETERS: dict[str, Any] = {
    "gaussian_smoothing": {
        "light": {"sigma": 1.0, "radius": 3},
        "strong": {"sigma": 2.0, "radius": 6},
        "rule": "radius = ceil(3 * sigma); weights exp(-k^2 / (2 sigma^2)), "
        "normalized to sum 1; separable: rows first, then columns",
    },
    "unsharp_mask": {
        "default": {"sigma": 2.0, "radius": 6, "amount": 1.0, "threshold": 0},
        "strong": {"sigma": 2.0, "radius": 6, "amount": 1.5, "threshold": 0},
        "rule": "blur = gaussian(sigma); out = orig + amount * (orig - blur) "
        "where |orig - blur| >= threshold, else orig",
    },
    "median": {
        "default": {"size": 3},
        "strong": {"size": 5},
        "rule": "median of the size x size neighbourhood (odd count, exact)",
    },
    "window_level_8bit_display": {
        "original": {"center": 128, "width": 256},
        "bone": {"center": 170, "width": 140},
        "soft_tissue": {"center": 80, "width": 120},
        "high_contrast": {"center": 128, "width": 128},
        "rule": "DICOM PS3.3 C.11.2.1.2 LINEAR on 0..255 values: "
        "x <= c - 0.5 - (w - 1) / 2 -> 0; x > c - 0.5 + (w - 1) / 2 -> 255; "
        "else ((x - (c - 0.5)) / (w - 1) + 0.5) * 255. "
        "center 128 / width 256 is the identity.",
        "note": "Display presets for CR/DX radiographs shown as 8-bit images. "
        "If the DICOM file has Window Center/Width, use those as the default. "
        "CT Hounsfield presets (e.g. bone 2000/300) do not apply to CR/DX.",
    },
    "conventions": {
        "border": "reflect (BORDER_REFLECT_101)",
        "rounding": "floor(v + 0.5), clamp 0..255, only once at the end",
    },
}


def _round_u8(values: F64) -> U8:
    return np.clip(np.floor(values + 0.5), 0, 255).astype(np.uint8)


def gaussian_kernel(sigma: float) -> F64:
    radius = math.ceil(3 * sigma)
    k = np.arange(-radius, radius + 1, dtype=np.float64)
    weights = np.exp(-(k**2) / (2 * sigma**2))
    out: F64 = weights / weights.sum()
    return out


def _convolve_1d(img: F64, kernel: F64, axis: int) -> F64:
    radius = (len(kernel) - 1) // 2
    pad = [(0, 0), (0, 0)]
    pad[axis] = (radius, radius)
    padded = np.pad(img, pad, mode="reflect")
    out = np.zeros_like(img)
    n = img.shape[axis]
    for i, w in enumerate(kernel):
        if axis == 1:
            out += w * padded[:, i : i + n]
        else:
            out += w * padded[i : i + n, :]
    return out


def gaussian_float(img: U8, sigma: float) -> F64:
    kernel = gaussian_kernel(sigma)
    rows = _convolve_1d(img.astype(np.float64), kernel, axis=1)
    return _convolve_1d(rows, kernel, axis=0)


def gaussian_smooth(img: U8, sigma: float) -> U8:
    return _round_u8(gaussian_float(img, sigma))


def unsharp_mask(
    img: U8, sigma: float = 2.0, amount: float = 1.0, threshold: int = 0
) -> U8:
    orig = img.astype(np.float64)
    detail = orig - gaussian_float(img, sigma)
    mask = np.abs(detail) >= threshold
    return _round_u8(np.where(mask, orig + amount * detail, orig))


def median_filter(img: U8, size: int = 3) -> U8:
    radius = size // 2
    padded = np.pad(img, radius, mode="reflect")
    windows = np.lib.stride_tricks.sliding_window_view(padded, (size, size))
    out: U8 = np.median(windows, axis=(-2, -1)).astype(np.uint8)
    return out


def window_level(img: U8, center: float, width: float) -> U8:
    x = img.astype(np.float64)
    if width <= 1:
        return np.where(x <= center - 0.5, 0, 255).astype(np.uint8)
    y = ((x - (center - 0.5)) / (width - 1) + 0.5) * 255.0
    return _round_u8(np.clip(y, 0, 255))


def synthetic_radiograph(width: int = 512, height: int = 640) -> U8:
    """Same generator as make_demo_dicoms.py (seed 0), with mild noise."""
    rng = np.random.default_rng(0)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    img = np.full((height, width), 20.0)
    cx = width * 0.5
    img += 70 * np.exp(-(((xx - cx) / (width * 0.28)) ** 2))
    dist = np.abs(xx - (cx + 0.08 * (yy - height / 2)))
    img += 130 * np.clip(1 - dist / (width * 0.08), 0, 1) ** 0.5
    img += rng.normal(0, 6, img.shape)
    out: U8 = np.clip(img, 0, 255).astype(np.uint8)
    return out


def references(img: U8) -> dict[str, U8]:
    return {
        "0_original": img,
        "1_unsharp_sigma2_amount1": unsharp_mask(img, 2.0, 1.0, 0),
        "2_gaussian_sigma1": gaussian_smooth(img, 1.0),
        "3_median_3x3": median_filter(img, 3),
        "4_window_bone_c170_w140": window_level(img, 170, 140),
    }


def test_vectors() -> dict[str, Any]:
    rng = np.random.default_rng(20)
    tiny = rng.integers(0, 256, size=(8, 8), dtype=np.uint8)
    tiny[3:5, :] = 250  # an edge to sharpen
    tiny[0, 0] = 0  # salt-and-pepper for the median
    tiny[6, 6] = 255
    return {
        "input": tiny.tolist(),
        "gaussian_sigma1": gaussian_smooth(tiny, 1.0).tolist(),
        "gaussian_sigma2": gaussian_smooth(tiny, 2.0).tolist(),
        "unsharp_sigma2_amount1": unsharp_mask(tiny, 2.0, 1.0, 0).tolist(),
        "median_3x3": median_filter(tiny, 3).tolist(),
        "median_5x5": median_filter(tiny, 5).tolist(),
        "window_bone_c170_w140": window_level(tiny, 170, 140).tolist(),
        "window_identity_c128_w256": window_level(tiny, 128, 256).tolist(),
        "gaussian_kernel_sigma1": [round(float(w), 10) for w in gaussian_kernel(1.0)],
        "tolerance": "exact match expected; allow +/-1 only if your platform "
        "uses float32 arithmetic",
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("f20_references"))
    p.add_argument("--image", type=Path, help="8-bit image (PNG/JPEG) to use")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    if args.image:
        img = np.asarray(Image.open(args.image).convert("L"), dtype=np.uint8)
    else:
        img = synthetic_radiograph()
    for name, arr in references(img).items():
        Image.fromarray(arr).save(args.out / f"{name}.png")
    (args.out / "test_vectors.json").write_text(json.dumps(test_vectors()) + "\n")
    (args.out / "parameters.json").write_text(json.dumps(PARAMETERS, indent=2) + "\n")
    assert np.array_equal(window_level(img, 128, 256), img), "identity window"
    print(f"wrote references to {args.out}")


if __name__ == "__main__":
    main()
