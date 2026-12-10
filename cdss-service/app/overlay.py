"""Overlay PNG (plan B5 step 9, D4, D11).

File name: {scan_id}_{model_version}.png, built only from validated values.
Written to a temporary file in the same directory, fsynced, chmod 0644 so the
backend container (different user, read-only mount) can read it, then moved
into place with an atomic rename. The image holds only pixels, boxes and
confidence labels: no names, IDs or dates.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.config import MODEL_VERSION_RE
from app.dicom_io import UInt8Array
from app.errors import StorageUnavailable
from app.schemas import Detection

BOX_COLOR = (255, 64, 64)
LABEL_TEXT_COLOR = (255, 255, 255)


def overlay_filename(scan_id: int, model_version: str) -> str:
    """The D11 rule. The backend (C4) must build the same name the same way."""
    if isinstance(scan_id, bool) or not isinstance(scan_id, int) or scan_id <= 0:
        raise ValueError("scan_id must be a positive integer")
    if len(model_version) > 64 or not MODEL_VERSION_RE.fullmatch(model_version):
        raise ValueError("model_version must match ^[A-Za-z0-9.-]+$")
    return f"{scan_id}_{model_version}.png"


def render_overlay(rgb: UInt8Array, detections: Sequence[Detection]) -> Image.Image:
    img = Image.fromarray(rgb, mode="RGB")
    width, height = img.size
    draw = ImageDraw.Draw(img)
    line = max(2, round(min(width, height) / 300))
    font_size = max(12, round(min(width, height) / 40))
    font = _font(font_size)
    for det in detections:
        x0 = det.x * width
        y0 = det.y * height
        x1 = (det.x + det.w) * width
        y1 = (det.y + det.h) * height
        draw.rectangle((x0, y0, x1, y1), outline=BOX_COLOR, width=line)
        text = f"{det.label} {det.confidence:.2f}"
        tb = draw.textbbox((0, 0), text, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pad = max(2, line)
        ty = y0 - th - 2 * pad if y0 - th - 2 * pad >= 0 else y0
        tx = min(x0, max(0.0, width - tw - 2 * pad))
        draw.rectangle((tx, ty, tx + tw + 2 * pad, ty + th + 2 * pad), fill=BOX_COLOR)
        draw.text(
            (tx + pad - tb[0], ty + pad - tb[1]), text, fill=LABEL_TEXT_COLOR, font=font
        )
    return img


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except (TypeError, OSError):  # Pillow < 10.1 or no FreeType
        return ImageFont.load_default()


def write_overlay_atomic(img: Image.Image, directory: Path, filename: str) -> Path:
    target = (directory / filename).resolve()
    if target.parent != directory.resolve():
        raise ValueError("overlay path escapes the overlay directory")
    tmp_path: str | None = None
    try:
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".png")
        with os.fdopen(fd, "wb") as fh:
            img.save(fh, format="PNG")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, target)
        tmp_path = None
    except OSError as exc:
        raise StorageUnavailable("Overlay storage is unavailable") from exc
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    return target


def check_overlay_dir_writable(directory: Path) -> None:
    """Startup check: create the directory if needed and prove it is writable."""
    directory.mkdir(parents=True, exist_ok=True)
    fd, probe = tempfile.mkstemp(dir=directory, prefix=".probe-")
    os.close(fd)
    os.unlink(probe)
