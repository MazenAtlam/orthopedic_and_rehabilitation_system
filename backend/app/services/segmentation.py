"""Bone segmentation (B2.1) and 3D model export as STL (B2.2), numpy only.

Segmentation: bone is the densest tissue on CT, so voxels at or above a
Hounsfield threshold (default 250 HU; cortical bone is roughly 700-3000 HU,
soft tissue 20-80 HU) are marked bone. For other modalities the threshold is
the 90th intensity percentile. A 6-neighbour majority filter then removes
isolated noise voxels. The mask has the same (z, y, x) grid as volume.bin.

STL: every exposed face of a bone voxel becomes two triangles, scaled by the
real voxel spacing in mm, so the model prints at true size. The mask is
downsampled first to keep the file small.
"""

from __future__ import annotations

import struct
from typing import Any

import numpy as np

from app.services.volume import Volume

CT_BONE_HU = 250.0


def _neighbours(mask: np.ndarray) -> np.ndarray:
    count = np.zeros(mask.shape, dtype=np.uint8)
    for axis in range(3):
        for step in (1, -1):
            shifted = np.roll(mask, step, axis=axis)
            edge: list[int | slice] = [slice(None)] * 3
            edge[axis] = 0 if step == 1 else -1
            shifted[tuple(edge)] = False
            count += shifted
    return count


def segment_bone(
    volume: Volume, threshold: float | None = None, clean: bool = True
) -> tuple[np.ndarray, dict[str, Any]]:
    voxels = volume.voxels
    if threshold is None:
        threshold = (
            CT_BONE_HU if volume.modality == "CT" else float(np.percentile(voxels, 90))
        )
    mask = voxels >= threshold
    removed = 0
    if clean and mask.ndim == 3:
        before = int(mask.sum())
        mask = mask & (_neighbours(mask) >= 2)  # drop isolated specks
        removed = before - int(mask.sum())
    dz, dy, dx = volume.spacing
    count = int(mask.sum())
    summary: dict[str, Any] = {
        "threshold": round(float(threshold), 1),
        "threshold_rule": (
            "CT bone >= 250 HU"
            if volume.modality == "CT"
            else "90th intensity percentile"
        ),
        "bone_voxels": count,
        "bone_fraction": round(count / mask.size, 4) if mask.size else 0.0,
        "bone_volume_ml": round(count * dz * dy * dx / 1000.0, 2),
        "noise_voxels_removed": removed,
        "slices_with_bone": int(mask.any(axis=(1, 2)).sum()),
    }
    if count:
        zs, ys, xs = np.nonzero(mask)
        summary["bounding_box"] = {
            "z": [int(zs.min()), int(zs.max())],
            "y": [int(ys.min()), int(ys.max())],
            "x": [int(xs.min()), int(xs.max())],
        }
    return mask, summary


def _downsample(mask: np.ndarray, factor: int) -> np.ndarray:
    if factor <= 1:
        return mask
    z, y, x = (s // factor * factor for s in mask.shape)
    m = mask[:z, :y, :x].reshape(
        z // factor, factor, y // factor, factor, x // factor, factor
    )
    return m.mean(axis=(1, 3, 5)) >= 0.5


# For each face direction: the 4 corner offsets (counter-clockwise seen from outside).
_FACES = {
    (2, 1): [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)],
    (2, -1): [(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)],
    (1, 1): [(0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)],
    (1, -1): [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)],
    (0, 1): [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)],
    (0, -1): [(0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)],
}  # offsets are (x, y, z); axis index is in (z, y, x) order


def mask_to_stl(
    mask: np.ndarray, spacing: tuple[float, float, float], max_triangles: int = 400_000
) -> bytes:
    """Binary STL of the mask's outer surface, in millimetres."""
    factor = 1
    while True:
        m = _downsample(mask, factor)
        padded = np.pad(m, 1)
        faces = []
        for (axis, step), corners in _FACES.items():
            neighbour = np.roll(padded, -step, axis=axis)
            exposed = padded & ~neighbour
            zyx = np.argwhere(exposed[1:-1, 1:-1, 1:-1])
            if len(zyx):
                faces.append((zyx, corners, axis, step))
        total = sum(2 * len(f[0]) for f in faces)
        if total <= max_triangles or factor >= 8:
            break
        factor *= 2
    dz, dy, dx = (s * factor for s in spacing)
    scale = np.array([dx, dy, dz], dtype=np.float32)
    chunks = []
    for zyx, corners, axis, step in faces:
        base = zyx[:, ::-1].astype(np.float32)  # -> (x, y, z)
        quad = (
            np.stack([base + np.array(c, dtype=np.float32) for c in corners], axis=1)
            * scale
        )
        normal = np.zeros(3, dtype=np.float32)
        normal[2 - axis] = step
        for tri in ((0, 1, 2), (0, 2, 3)):
            rec = np.zeros(
                len(quad), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]
            )
            rec["n"] = normal
            rec["v"] = quad[:, tri, :]
            chunks.append(rec)
    records = (
        np.concatenate(chunks)
        if chunks
        else np.zeros(0, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    )
    header = b"HCIS bone model (mm), binary STL".ljust(80, b" ")
    return header + struct.pack("<I", len(records)) + records.tobytes()
