"""Unit: DICOM reading, validation and preprocessing (plan section 7, B5 steps 4-5)."""

from __future__ import annotations

import numpy as np
import pytest
from factory import gradient, make_dataset, make_dicom_bytes, to_bytes
from pydicom.dataset import Dataset
from pydicom.uid import JPEG2000Lossless, RLELossless

from app import dicom_io
from app.errors import UnsupportedImage


def prepare(ds: Dataset) -> dicom_io.PreparedImage:
    ds2 = dicom_io.read_dicom(to_bytes(ds))
    dicom_io.validate(ds2)
    return dicom_io.preprocess(ds2)


def test_output_shape_dtype_and_range() -> None:
    img = prepare(make_dataset(gradient(160, 120)))
    assert img.rgb.shape == (120, 160, 3)
    assert img.rgb.dtype == np.uint8
    assert img.rgb.flags["C_CONTIGUOUS"]
    assert (img.width, img.height) == (160, 120)
    assert img.rgb.min() >= 0 and img.rgb.max() <= 255
    # 3 identical channels
    assert np.array_equal(img.rgb[..., 0], img.rgb[..., 1])
    assert np.array_equal(img.rgb[..., 1], img.rgb[..., 2])


def test_8bit_monochrome2_is_identity_parity_with_png() -> None:
    px = gradient()
    img = prepare(make_dataset(px))
    assert np.array_equal(img.rgb[..., 0], px)


def test_rescale_slope_one_keeps_pixels_unchanged() -> None:
    px = gradient()
    img = prepare(make_dataset(px, RescaleSlope=1, RescaleIntercept=0))
    assert np.array_equal(img.rgb[..., 0], px)


def test_monochrome1_is_inverted() -> None:
    px = gradient()
    img = prepare(make_dataset((255 - px).astype(np.uint8), photometric="MONOCHROME1"))
    assert np.array_equal(img.rgb[..., 0], px)


def test_voi_window_linear_is_applied() -> None:
    px = np.array([[0, 1000, 1500, 2000, 2500, 3000, 4095]], dtype=np.uint16)
    ds = make_dataset(px, bits_stored=12, WindowCenter=2000, WindowWidth=1001)
    out = prepare(ds).rgb[0, :, 0]
    # Below the window -> 0, above -> 255, center -> mid-grey (PS3.3 C.11.2.1.2).
    assert out[0] == 0 and out[1] == 0
    assert out[-1] == 255 and out[-2] == 255
    assert out[3] == 128
    assert out[2] == 0 and out[4] == 255  # 1500 and 2500 are outside [1500, 2500)


def test_voi_window_differs_from_minmax() -> None:
    rng = np.random.default_rng(0)
    px = rng.integers(0, 4096, size=(50, 50), dtype=np.uint16)
    with_window = prepare(
        make_dataset(px, bits_stored=12, WindowCenter=1000, WindowWidth=500)
    ).rgb
    without = prepare(make_dataset(px, bits_stored=12)).rgb
    assert not np.array_equal(with_window, without)
    assert (with_window == 255).mean() > 0.5  # most pixels are above the window


def test_voi_lut_sequence_is_applied() -> None:
    px = np.array([[0, 1, 2, 3]], dtype=np.uint16)
    ds = make_dataset(px, bits_stored=12)
    item = Dataset()
    item.add_new("LUTDescriptor", "US", [4, 0, 8])
    item.add_new("LUTData", "US", [255, 128, 64, 0])  # inverting LUT
    ds.VOILUTSequence = [item]
    out = prepare(ds).rgb[0, :, 0]
    assert list(out) == [255, 128, 64, 0]


def test_16bit_without_window_is_minmax_scaled() -> None:
    px = np.array([[100, 1100, 2100]], dtype=np.uint16)
    out = prepare(make_dataset(px, bits_stored=12)).rgb[0, :, 0]
    assert list(out) == [0, 128, 255]


def test_constant_image_does_not_divide_by_zero() -> None:
    px = np.full((10, 10), 1000, dtype=np.uint16)
    out = prepare(make_dataset(px, bits_stored=12)).rgb
    assert out.max() == 0


@pytest.mark.parametrize("syntax", [RLELossless, JPEG2000Lossless])
def test_compressed_transfer_syntaxes_decode(syntax: str) -> None:
    px = gradient()
    ds = make_dataset(px)
    ds.compress(syntax)
    assert np.array_equal(prepare(ds).rgb[..., 0], px)


def test_not_dicom_is_rejected() -> None:
    with pytest.raises(UnsupportedImage, match="not a DICOM"):
        dicom_io.read_dicom(b"\x89PNG\r\n\x1a\n not a dicom file")


def test_truncated_dicom_is_rejected() -> None:
    data = make_dicom_bytes()
    ds = dicom_io.read_dicom(data[: len(data) // 2])
    with pytest.raises(UnsupportedImage):
        dicom_io.validate(ds)
        dicom_io.preprocess(ds)


@pytest.mark.parametrize("modality", ["US", "NM", ""])
def test_wrong_modality_is_rejected(modality: str) -> None:
    with pytest.raises(UnsupportedImage, match="modality"):
        dicom_io.validate(make_dataset(modality=modality))


@pytest.mark.parametrize("modality", ["CR", "DX", "CT", "MR"])
def test_supported_modalities_are_accepted(modality: str) -> None:
    dicom_io.validate(make_dataset(modality=modality))


def test_multi_frame_is_rejected() -> None:
    with pytest.raises(UnsupportedImage, match="Multi-frame"):
        dicom_io.validate(make_dataset(NumberOfFrames=2))


def test_missing_pixel_data_is_rejected() -> None:
    ds = make_dataset()
    del ds.PixelData
    with pytest.raises(UnsupportedImage, match="no pixel data"):
        dicom_io.validate(ds)


def test_rgb_is_rejected() -> None:
    with pytest.raises(UnsupportedImage, match="grayscale"):
        dicom_io.validate(make_dataset(SamplesPerPixel=3))


def test_undecodable_pixel_data_gives_422_message() -> None:
    ds = make_dataset()
    ds.PixelData = b"\x00\x01"  # far too short for Rows x Columns
    with pytest.raises(UnsupportedImage, match="could not be decoded"):
        dicom_io.preprocess(ds)
