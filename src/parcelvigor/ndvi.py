# SPDX-License-Identifier: GPL-2.0-or-later
"""NDVI and cloud masking for Sentinel-2 L2A, as pure array functions.

Nothing here reads files or talks to a server, so every rule can be checked
by unit tests on hand-made arrays.

Scaling convention
------------------
Sentinel-2 L2A bands are stored as unsigned 16-bit digital numbers (DN). The
surface reflectance is ``DN * scale + offset``, with ``scale = 1e-4``. Since
processing baseline 04.00 (January 2022) ESA adds 1000 to every DN, which the
offset ``-0.1`` removes. NDVI is unchanged by the scale but **not** by the
offset, so both must be applied before the ratio. See
:func:`parcelvigor.stac.reflectance_conversion` for how they are obtained.
A DN of 0 means "no data" and never yields a value.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

# Scene Classification Layer (SCL) codes of the Sen2Cor L2A processor
# (Sentinel-2 L2A product specification, "Scene Classification").
SCL_NO_DATA = 0
SCL_SATURATED_OR_DEFECTIVE = 1
SCL_DARK_AREA_PIXELS = 2
SCL_CLOUD_SHADOWS = 3
SCL_VEGETATION = 4
SCL_NOT_VEGETATED = 5
SCL_WATER = 6
SCL_UNCLASSIFIED = 7
SCL_CLOUD_MEDIUM_PROBABILITY = 8
SCL_CLOUD_HIGH_PROBABILITY = 9
SCL_THIN_CIRRUS = 10
SCL_SNOW_OR_ICE = 11

# Classes whose pixels are left out of every statistic. Saturated or
# defective pixels are excluded too: their DN is not a measurement. Dark
# area pixels (2, mostly terrain shadow) and unclassified pixels (7) are
# kept; dropping them would remove much of a north-facing forest parcel in
# winter, which is a known limitation rather than something to hide.
SCL_EXCLUDED_CLASSES: frozenset[int] = frozenset(
    {
        SCL_NO_DATA,
        SCL_SATURATED_OR_DEFECTIVE,
        SCL_CLOUD_SHADOWS,
        SCL_CLOUD_MEDIUM_PROBABILITY,
        SCL_CLOUD_HIGH_PROBABILITY,
        SCL_THIN_CIRRUS,
        SCL_SNOW_OR_ICE,
    }
)

DEFAULT_REFLECTANCE_SCALE = 1e-4
DEFAULT_REFLECTANCE_OFFSET = 0.0
NODATA_DN = 0

# Below this sum of reflectances the ratio is dominated by noise and the
# pixel is reported as undefined instead.
MIN_REFLECTANCE_SUM = 1e-6


def to_reflectance(
    digital_numbers: npt.ArrayLike,
    scale: float = DEFAULT_REFLECTANCE_SCALE,
    offset: float = DEFAULT_REFLECTANCE_OFFSET,
    nodata: int | None = NODATA_DN,
) -> npt.NDArray[np.float32]:
    """Convert digital numbers to surface reflectance.

    Args:
        digital_numbers: Band values as stored in the product.
        scale: Multiplicative factor (1e-4 for Sentinel-2 L2A).
        offset: Additive term applied after scaling, in reflectance units.
        nodata: DN that marks a missing value, or None if there is none.

    Returns:
        Reflectance as float32, NaN where the input was ``nodata`` or NaN.
    """
    values = np.asarray(digital_numbers)
    reflectance = values.astype(np.float32) * np.float32(scale) + np.float32(offset)
    if nodata is not None:
        reflectance[values == nodata] = np.nan
    return reflectance


def compute_ndvi(
    red: npt.ArrayLike,
    nir: npt.ArrayLike,
    scale: float = DEFAULT_REFLECTANCE_SCALE,
    offset: float = DEFAULT_REFLECTANCE_OFFSET,
    nodata: int | None = NODATA_DN,
) -> npt.NDArray[np.float32]:
    """Normalised difference vegetation index, ``(nir - red) / (nir + red)``.

    Args:
        red: Red band (Sentinel-2 B04) digital numbers.
        nir: Near-infrared band (B08) digital numbers, same shape as ``red``.
        scale: Reflectance scale shared by both bands.
        offset: Reflectance offset shared by both bands.
        nodata: DN that marks a missing value in either band. Pass None
            when the inputs are already reflectances.

    Returns:
        NDVI as float32 in [-1, 1]. NaN where either band is missing or NaN,
        or where the reflectance sum is below :data:`MIN_REFLECTANCE_SUM`.
        Values pushed slightly outside [-1, 1] by a negative reflectance
        (possible on very dark pixels once the offset is applied) are
        clipped to the valid range.

    Raises:
        ValueError: The two bands do not have the same shape.
    """
    red_reflectance = to_reflectance(red, scale, offset, nodata)
    nir_reflectance = to_reflectance(nir, scale, offset, nodata)
    if red_reflectance.shape != nir_reflectance.shape:
        raise ValueError(
            f"red and nir must have the same shape, got {red_reflectance.shape} "
            f"and {nir_reflectance.shape}"
        )

    total = nir_reflectance + red_reflectance
    defined = total > MIN_REFLECTANCE_SUM  # False for NaN as well
    ndvi = np.full(total.shape, np.nan, dtype=np.float32)
    np.divide(nir_reflectance - red_reflectance, total, out=ndvi, where=defined)
    return np.clip(ndvi, -1.0, 1.0, out=ndvi)


def build_valid_mask(scl: npt.ArrayLike) -> npt.NDArray[np.bool_]:
    """Pixels usable for vegetation statistics according to the SCL band.

    Args:
        scl: Scene classification codes, any integer dtype.

    Returns:
        A boolean array, True where the class is not in
        :data:`SCL_EXCLUDED_CLASSES`.
    """
    codes = np.asarray(scl)
    return ~np.isin(codes, list(SCL_EXCLUDED_CLASSES))


def apply_mask(
    ndvi: npt.NDArray[np.float32], valid: npt.NDArray[np.bool_]
) -> npt.NDArray[np.float32]:
    """Replace the NDVI of unusable pixels by NaN.

    Args:
        ndvi: NDVI array.
        valid: Mask of usable pixels, same shape.

    Returns:
        A new array, NaN wherever ``valid`` is False.

    Raises:
        ValueError: The shapes differ.
    """
    if ndvi.shape != valid.shape:
        raise ValueError(f"mask shape {valid.shape} differs from NDVI shape {ndvi.shape}")
    return np.where(valid, ndvi, np.float32(np.nan)).astype(np.float32)
