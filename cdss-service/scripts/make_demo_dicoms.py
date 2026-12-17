"""MOCK of the A4 DICOM wrapper, plus invalid files for the B6 error tests.

Same tag rules as A4: modality DX, MONOCHROME2, 8-bit unsigned, new Study /
Series / SOP Instance UIDs, synthetic PatientName / PatientID / birth date, one
instance per study (D12). MONOCHROME1 variants store inverted pixels.
The raw pixels are decoded once and stored, so DICOM pixels == PNG pixels.

Usage:
    # synthetic radiograph-like images (no dataset needed)
    python scripts/make_demo_dicoms.py --out demo
    # wrap real FracAtlas test-split images
    python scripts/make_demo_dicoms.py --out demo --images img1.jpg img2.jpg

Output:
    demo/valid/*.dcm (+ matching .png for the parity check)
    demo/invalid/*.dcm (each should be rejected with 422)
    demo/multi_instance/*.dcm (two instances in one study -> 422, D12)
    demo/manifest.csv
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
from pathlib import Path

import numpy as np
from PIL import Image
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import (
    UID,
    ExplicitVRLittleEndian,
    JPEG2000Lossless,
    RLELossless,
    SecondaryCaptureImageStorage,
    generate_uid,
)

DX_SOP_CLASS = UID(
    "1.2.840.10008.5.1.4.1.1.1.1"
)  # Digital X-Ray Image - For Presentation
CT_SOP_CLASS = UID("1.2.840.10008.5.1.4.1.1.2")


def synthetic_radiograph(
    seed: int, width: int = 1024, height: int = 1280
) -> np.ndarray:
    """Dark background, soft tissue, a bright long bone. 8-bit grayscale."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    img = np.full((height, width), 20.0, np.float32)
    cx = width * (0.45 + 0.1 * rng.random())
    tissue = np.exp(-(((xx - cx) / (width * 0.28)) ** 2))
    img += 70 * tissue
    bone_w = width * (0.07 + 0.03 * rng.random())
    tilt = (rng.random() - 0.5) * 0.3
    dist = np.abs(xx - (cx + tilt * (yy - height / 2)))
    img += 130 * np.clip(1 - dist / bone_w, 0, 1) ** 0.5
    img += rng.normal(0, 4, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def base_dataset(
    pixels: np.ndarray,
    patient_index: int,
    *,
    modality: str = "DX",
    photometric: str = "MONOCHROME2",
    study_uid: str | None = None,
    instance_number: int = 1,
) -> Dataset:
    meta = FileMetaDataset()
    sop_class = DX_SOP_CLASS if modality in ("DX", "CR") else CT_SOP_CLASS
    meta.MediaStorageSOPClassUID = sop_class
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.ImplementationClassUID = generate_uid()

    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = sop_class
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = study_uid or generate_uid()
    ds.SeriesInstanceUID = generate_uid()
    ds.Modality = modality
    ds.PatientName = f"TEST^PATIENT{patient_index:02d}"
    ds.PatientID = f"SYN{patient_index:04d}"
    ds.PatientBirthDate = (
        dt.date(1980, 1, 1) + dt.timedelta(days=97 * patient_index)
    ).strftime("%Y%m%d")
    ds.PatientSex = "O"
    ds.StudyDate = dt.date.today().strftime("%Y%m%d")
    ds.StudyDescription = "Synthetic radiograph (Team 03 demo)"
    ds.InstitutionName = "Synthetic Test Hospital"
    ds.AccessionNumber = f"ACC{patient_index:05d}"
    ds.InstanceNumber = instance_number
    ds.SeriesNumber = 1
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = photometric
    ds.Rows, ds.Columns = int(pixels.shape[0]), int(pixels.shape[1])
    ds.BitsAllocated = 8 if pixels.dtype == np.uint8 else 16
    ds.BitsStored = ds.BitsAllocated if pixels.dtype == np.uint8 else 12
    ds.HighBit = ds.BitsStored - 1
    ds.PixelRepresentation = 0
    ds.PixelData = np.ascontiguousarray(pixels).tobytes()
    return ds


def save(ds: Dataset, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(path, enforce_file_format=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("demo"))
    p.add_argument("--images", nargs="*", type=Path, default=[])
    p.add_argument(
        "--count", type=int, default=10, help="synthetic images if --images is empty"
    )
    p.add_argument("--mono1", type=int, default=2, help="how many MONOCHROME1 variants")
    args = p.parse_args()

    rows: list[dict[str, str]] = []

    if args.images:
        sources = [
            (f.stem, np.asarray(Image.open(f).convert("L"), dtype=np.uint8))
            for f in args.images
        ]
    else:
        sources = [
            (f"synthetic_{i:02d}", synthetic_radiograph(seed=i))
            for i in range(args.count)
        ]

    valid = args.out / "valid"
    valid.mkdir(parents=True, exist_ok=True)
    for idx, (name, pixels) in enumerate(sources, start=1):
        Image.fromarray(pixels).save(valid / f"{name}.png")
        save(base_dataset(pixels, idx), valid / f"{name}_mono2.dcm")
        rows.append(
            {"file": f"valid/{name}_mono2.dcm", "expect": "200", "note": "MONOCHROME2"}
        )
        if idx <= args.mono1:
            inv = base_dataset(
                (255 - pixels).astype(np.uint8), 100 + idx, photometric="MONOCHROME1"
            )
            save(inv, valid / f"{name}_mono1.dcm")
            rows.append(
                {
                    "file": f"valid/{name}_mono1.dcm",
                    "expect": "200",
                    "note": "MONOCHROME1, same boxes as mono2",
                }
            )

    # Compressed transfer syntaxes (decoder test, B5 step 4).
    first = sources[0][1]
    rle = base_dataset(first, 200)
    rle.compress(RLELossless)
    save(rle, valid / "compressed_rle.dcm")
    rows.append(
        {"file": "valid/compressed_rle.dcm", "expect": "200", "note": "RLE Lossless"}
    )
    try:
        j2k = base_dataset(first, 201)
        j2k.compress(JPEG2000Lossless)
        save(j2k, valid / "compressed_j2k.dcm")
        rows.append(
            {
                "file": "valid/compressed_j2k.dcm",
                "expect": "200",
                "note": "JPEG 2000 Lossless",
            }
        )
    except Exception as exc:  # encoder plugin missing
        print(f"skipped JPEG 2000 sample: {exc}")

    # 12-bit with a VOI window (VOI LUT test).
    px16 = first.astype(np.uint16) * 16
    win = base_dataset(px16, 202)
    win.WindowCenter, win.WindowWidth = 2048, 4096
    save(win, valid / "windowed_12bit.dcm")
    rows.append(
        {
            "file": "valid/windowed_12bit.dcm",
            "expect": "200",
            "note": "12-bit, Window 2048/4096",
        }
    )

    invalid = args.out / "invalid"
    save(base_dataset(first, 300, modality="CT"), invalid / "wrong_modality_ct.dcm")
    rows.append(
        {
            "file": "invalid/wrong_modality_ct.dcm",
            "expect": "422",
            "note": "modality CT",
        }
    )

    mf = base_dataset(np.concatenate([first, first]), 301)
    mf.NumberOfFrames = 2
    mf.Rows = first.shape[0]
    save(mf, invalid / "multi_frame.dcm")
    rows.append(
        {"file": "invalid/multi_frame.dcm", "expect": "422", "note": "2 frames"}
    )

    rgb = base_dataset(first, 302)
    rgb.SamplesPerPixel = 3
    rgb.PhotometricInterpretation = "RGB"
    rgb.PlanarConfiguration = 0
    rgb.PixelData = np.repeat(first[:, :, None], 3, axis=2).tobytes()
    save(rgb, invalid / "rgb.dcm")
    rows.append({"file": "invalid/rgb.dcm", "expect": "422", "note": "RGB"})

    # Secondary Capture without pixel data (Orthanc accepts it, service rejects).
    nopix = base_dataset(first, 303)
    del nopix.PixelData
    nopix.SOPClassUID = SecondaryCaptureImageStorage
    nopix.file_meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    save(nopix, invalid / "no_pixel_data.dcm")
    rows.append(
        {"file": "invalid/no_pixel_data.dcm", "expect": "422", "note": "no PixelData"}
    )

    multi = args.out / "multi_instance"
    study = generate_uid()
    for n in (1, 2):
        save(
            base_dataset(first, 400, study_uid=study, instance_number=n),
            multi / f"instance_{n}.dcm",
        )
    rows.append(
        {
            "file": "multi_instance/instance_1.dcm + instance_2.dcm",
            "expect": "422",
            "note": "one study, two instances (D12)",
        }
    )

    with (args.out / "manifest.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "expect", "note"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} cases to {args.out} (see manifest.csv)")


if __name__ == "__main__":
    main()
