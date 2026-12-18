# SPDX-License-Identifier: GPL-2.0-or-later
"""NDVI arithmetic and SCL masking."""

from __future__ import annotations

import numpy as np
import pytest

from parcelvigor.ndvi import (
    SCL_EXCLUDED_CLASSES,
    apply_mask,
    build_valid_mask,
    compute_ndvi,
    to_reflectance,
)


def test_typical_vegetation_value() -> None:
    # Reflectances 0.1 (red) and 0.3 (nir): (0.3 - 0.1) / (0.3 + 0.1) = 0.5
    ndvi = compute_ndvi(np.array([[1000]]), np.array([[3000]]))
    assert ndvi.dtype == np.float32
    assert ndvi[0, 0] == pytest.approx(0.5)


def test_bare_soil_and_water_values() -> None:
    red = np.array([2000, 600], dtype=np.uint16)
    nir = np.array([2500, 300], dtype=np.uint16)
    assert compute_ndvi(red, nir) == pytest.approx([500 / 4500, -300 / 900], rel=1e-6)


def test_scale_alone_does_not_change_ndvi() -> None:
    red, nir = np.array([1234, 50]), np.array([4321, 900])
    assert compute_ndvi(red, nir, scale=1.0) == pytest.approx(compute_ndvi(red, nir, scale=1e-4))


def test_offset_is_applied_before_the_ratio() -> None:
    # Baseline 04.00 DNs: reflectance = DN * 1e-4 - 0.1, so 2000 -> 0.1 and 4000 -> 0.3.
    with_offset = compute_ndvi(np.array([2000]), np.array([4000]), offset=-0.1)
    without_offset = compute_ndvi(np.array([2000]), np.array([4000]))
    assert with_offset[0] == pytest.approx(0.5)
    assert without_offset[0] == pytest.approx(2000 / 6000)


def test_zero_denominator_gives_nan_without_warning() -> None:
    # Both reflectances are exactly 0 once the offset is applied.
    with np.errstate(all="raise"):
        ndvi = compute_ndvi(np.array([1000]), np.array([1000]), offset=-0.1)
    assert np.isnan(ndvi[0])


def test_nodata_in_either_band_gives_nan() -> None:
    ndvi = compute_ndvi(np.array([0, 1000, 1000]), np.array([3000, 0, 3000]))
    assert np.isnan(ndvi[:2]).all()
    assert ndvi[2] == pytest.approx(0.5)


def test_nan_inputs_propagate_when_already_reflectance() -> None:
    red = np.array([0.1, np.nan, 0.1])
    nir = np.array([0.3, 0.3, np.nan])
    ndvi = compute_ndvi(red, nir, scale=1.0, nodata=None)
    assert ndvi[0] == pytest.approx(0.5)
    assert np.isnan(ndvi[1:]).all()


def test_negative_reflectance_is_clipped_to_the_valid_range() -> None:
    # red DN 900 with offset -0.1 is a reflectance of -0.01.
    ndvi = compute_ndvi(np.array([900]), np.array([3000]), offset=-0.1)
    assert ndvi[0] == 1.0


def test_band_shapes_must_match() -> None:
    with pytest.raises(ValueError, match="same shape"):
        compute_ndvi(np.zeros((2, 2)), np.zeros((2, 3)))


def test_to_reflectance_masks_nodata_only() -> None:
    reflectance = to_reflectance(np.array([0, 1, 10000]), scale=1e-4, offset=-0.1)
    assert np.isnan(reflectance[0])
    assert reflectance[1:] == pytest.approx([-0.0999, 0.9])


SCL_EXPECTED_VALIDITY = {
    0: False,  # no data
    1: False,  # saturated or defective
    2: True,  # dark area pixels
    3: False,  # cloud shadows
    4: True,  # vegetation
    5: True,  # not vegetated
    6: True,  # water
    7: True,  # unclassified
    8: False,  # cloud, medium probability
    9: False,  # cloud, high probability
    10: False,  # thin cirrus
    11: False,  # snow or ice
}


@pytest.mark.parametrize(("code", "valid"), SCL_EXPECTED_VALIDITY.items())
def test_validity_of_each_scl_class(code: int, valid: bool) -> None:
    assert build_valid_mask(np.array([code], dtype=np.uint8))[0] == valid


def test_excluded_classes_match_the_documented_list() -> None:
    assert {code for code, valid in SCL_EXPECTED_VALIDITY.items() if not valid} == set(
        SCL_EXCLUDED_CLASSES
    )


def test_mask_keeps_the_array_shape() -> None:
    scl = np.array([[4, 9], [3, 5]], dtype=np.uint8)
    assert build_valid_mask(scl).tolist() == [[True, False], [False, True]]


def test_apply_mask_replaces_invalid_pixels_by_nan() -> None:
    ndvi = np.array([0.2, 0.4, 0.6], dtype=np.float32)
    masked = apply_mask(ndvi, np.array([True, False, True]))
    assert masked[0] == pytest.approx(0.2)
    assert np.isnan(masked[1])
    assert ndvi[1] == pytest.approx(0.4), "the input must not be modified"


def test_apply_mask_checks_shapes() -> None:
    with pytest.raises(ValueError, match="mask shape"):
        apply_mask(np.zeros(3, dtype=np.float32), np.ones(2, dtype=bool))
