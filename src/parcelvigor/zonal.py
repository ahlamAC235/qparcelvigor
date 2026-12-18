# SPDX-License-Identifier: GPL-2.0-or-later
"""Zonal statistics of one parcel over a single-band NDVI raster.

Each parcel is read through a window covering its bounding box only, so the
cost is proportional to the parcel size and never to the raster size.

Conventions:

* A pixel belongs to the parcel when its centre lies inside the geometry
  (GDAL's default rasterisation rule, ``all_touched=False``). A parcel that
  contains no pixel centre is too small to measure and yields None.
* NaN in the raster marks a pixel without a usable value (no data, cloud,
  shadow...). Pixels of the parcel that fall outside the raster count as
  NaN too, so a parcel half outside the scene gets a valid ratio of 0.5.
* ``n_pixels`` counts every pixel of the parcel, ``valid_pixel_ratio`` the
  share that had a value. Mean, median and standard deviation (population,
  ``ddof=0``) are computed on the valid pixels only.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt
from rasterio.features import geometry_mask
from rasterio.io import DatasetReader
from rasterio.transform import Affine
from rasterio.windows import Window
from rasterio.windows import transform as window_transform

logger = logging.getLogger(__name__)

Bounds = tuple[float, float, float, float]


@dataclass(frozen=True)
class ZonalStatistics:
    """NDVI statistics of one parcel in one scene.

    Attributes:
        ndvi_mean: Mean NDVI of the valid pixels, None if there are none.
        ndvi_median: Median NDVI of the valid pixels, None if there are none.
        ndvi_std: Population standard deviation, None if there are no valid pixels.
        valid_pixel_ratio: Valid pixels divided by ``n_pixels``, in [0, 1].
        n_pixels: Pixels whose centre lies inside the parcel.
    """

    ndvi_mean: float | None
    ndvi_median: float | None
    ndvi_std: float | None
    valid_pixel_ratio: float
    n_pixels: int


def _coordinates(geometry: Mapping[str, Any]) -> Iterator[tuple[float, float]]:
    def walk(node: Any) -> Iterator[tuple[float, float]]:
        if node and isinstance(node[0], (int, float)):
            yield float(node[0]), float(node[1])
        else:
            for child in node:
                yield from walk(child)

    return walk(geometry["coordinates"])


def geometry_bounds(geometry: Mapping[str, Any]) -> Bounds:
    """Bounding box of a GeoJSON geometry.

    Args:
        geometry: GeoJSON-like mapping with ``coordinates``.

    Returns:
        ``(min_x, min_y, max_x, max_y)``.

    Raises:
        ValueError: The geometry has no coordinates.
    """
    points = list(_coordinates(geometry))
    if not points:
        raise ValueError("geometry has no coordinates")
    xs, ys = zip(*points, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def pixel_window(transform: Affine, bounds: Bounds) -> Window:
    """Smallest whole-pixel window containing the bounds.

    The window may extend beyond the raster; :func:`read_window` handles
    that. The raster must be north-up (no rotation), as Sentinel-2 tiles are.

    Args:
        transform: Affine transform of the raster.
        bounds: ``(min_x, min_y, max_x, max_y)`` in the raster CRS.

    Returns:
        The window, in pixel offsets of the raster.
    """
    inverse = ~transform

    # Coefficients applied by hand: recent affine releases deprecate the
    # `*` operator for points, older ones (bundled with some QGIS builds)
    # do not support `@`.
    def to_pixel(x: float, y: float) -> tuple[float, float]:
        return (
            inverse.a * x + inverse.b * y + inverse.c,
            inverse.d * x + inverse.e * y + inverse.f,
        )

    col_a, row_a = to_pixel(bounds[0], bounds[3])
    col_b, row_b = to_pixel(bounds[2], bounds[1])
    col_off = math.floor(min(col_a, col_b))
    row_off = math.floor(min(row_a, row_b))
    width = max(math.ceil(max(col_a, col_b)) - col_off, 1)
    height = max(math.ceil(max(row_a, row_b)) - row_off, 1)
    return Window(col_off, row_off, width, height)


def read_window(dataset: DatasetReader, window: Window, band: int = 1) -> npt.NDArray[np.float32]:
    """Read a window as float32, filling the part outside the raster with NaN.

    Args:
        dataset: Open raster.
        window: Whole-pixel window, possibly partly or fully outside.
        band: Band index, starting at 1.

    Returns:
        Array of shape ``(window.height, window.width)``.
    """
    height, width = int(window.height), int(window.width)
    values = np.full((height, width), np.nan, dtype=np.float32)
    col_off, row_off = int(window.col_off), int(window.row_off)
    col_start, row_start = max(col_off, 0), max(row_off, 0)
    col_stop = min(col_off + width, dataset.width)
    row_stop = min(row_off + height, dataset.height)
    if col_start >= col_stop or row_start >= row_stop:
        return values
    inside = Window(col_start, row_start, col_stop - col_start, row_stop - row_start)
    data = dataset.read(band, window=inside, masked=True).astype(np.float32)
    values[row_start - row_off : row_stop - row_off, col_start - col_off : col_stop - col_off] = (
        data.filled(np.nan)
    )
    return values


def summarise(values: npt.NDArray[np.float32]) -> ZonalStatistics:
    """Statistics of the pixel values of one parcel.

    Args:
        values: One value per pixel of the parcel, NaN where unusable.
            Must not be empty.

    Returns:
        The statistics.
    """
    valid = values[~np.isnan(values)]
    n_pixels = int(values.size)
    if valid.size == 0:
        return ZonalStatistics(None, None, None, 0.0, n_pixels)
    as_double = valid.astype(np.float64)
    return ZonalStatistics(
        ndvi_mean=float(as_double.mean()),
        ndvi_median=float(np.median(as_double)),
        ndvi_std=float(as_double.std()),
        valid_pixel_ratio=valid.size / n_pixels,
        n_pixels=n_pixels,
    )


def parcel_statistics(
    raster_dataset: DatasetReader,
    geometry: Mapping[str, Any],
    label: str = "parcel",
) -> ZonalStatistics | None:
    """NDVI statistics of one parcel.

    Args:
        raster_dataset: Single-band NDVI raster, NaN or nodata where a pixel
            is unusable.
        geometry: GeoJSON geometry of the parcel, in the raster CRS.
        label: Name used in log messages, typically the parcel id.

    Returns:
        The statistics, or None when no pixel centre falls inside the
        parcel (a parcel smaller than about one pixel).
    """
    window = pixel_window(raster_dataset.transform, geometry_bounds(geometry))
    inside = geometry_mask(
        [geometry],
        out_shape=(int(window.height), int(window.width)),
        transform=window_transform(window, raster_dataset.transform),
        invert=True,
    )
    if not inside.any():
        logger.debug("%s contains no pixel centre, too small to measure", label)
        return None
    values = read_window(raster_dataset, window)
    return summarise(values[inside])
