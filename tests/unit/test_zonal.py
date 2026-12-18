# SPDX-License-Identifier: GPL-2.0-or-later
"""Zonal statistics on synthetic rasters with known answers."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from rasterio.io import DatasetReader, MemoryFile
from rasterio.transform import from_origin
from rasterio.windows import Window

from parcelvigor.zonal import (
    geometry_bounds,
    parcel_statistics,
    pixel_window,
    read_window,
    summarise,
)

# A 10 x 10 raster of 10 m pixels whose upper-left corner is (0, 100).
# Pixel (row, col) covers x in [10 col, 10 col + 10] and y in
# [90 - 10 row, 100 - 10 row]; its value is 10 * row + col.
TRANSFORM = from_origin(0, 100, 10, 10)
VALUES = np.arange(100, dtype=np.float32).reshape(10, 10)


@pytest.fixture
def raster() -> Iterator[DatasetReader]:
    yield from open_raster(VALUES)


def open_raster(values: np.ndarray) -> Iterator[DatasetReader]:
    with MemoryFile() as memory:
        profile = {
            "driver": "GTiff",
            "width": values.shape[1],
            "height": values.shape[0],
            "count": 1,
            "dtype": "float32",
            "crs": "EPSG:2154",
            "transform": TRANSFORM,
            "nodata": float("nan"),
        }
        with memory.open(**profile) as writer:
            writer.write(values, 1)
        with memory.open() as dataset:
            yield dataset


def box(min_x: float, min_y: float, max_x: float, max_y: float) -> dict[str, Any]:
    ring = [[min_x, min_y], [max_x, min_y], [max_x, max_y], [min_x, max_y], [min_x, min_y]]
    return {"type": "Polygon", "coordinates": [ring]}


def test_known_answer_for_an_aligned_square(raster: DatasetReader) -> None:
    # Columns 2..4 and rows 3..5: values 32, 33, 34, 42, 43, 44, 52, 53, 54.
    stats = parcel_statistics(raster, box(20, 40, 50, 70))
    assert stats is not None
    assert stats.n_pixels == 9
    assert stats.valid_pixel_ratio == 1.0
    assert stats.ndvi_mean == pytest.approx(43.0)
    assert stats.ndvi_median == pytest.approx(43.0)
    assert stats.ndvi_std == pytest.approx(np.std([32, 33, 34, 42, 43, 44, 52, 53, 54]))


def test_only_pixel_centres_inside_the_parcel_count(raster: DatasetReader) -> None:
    # Column centres are at x = 5, 15, 25, 35: only 15 and 25 lie in [6, 34].
    # Row centres are at y = 95, 85, 75: only 95 and 85 lie in [76, 100].
    stats = parcel_statistics(raster, box(6, 76, 34, 100))
    assert stats is not None
    assert stats.n_pixels == 4
    assert stats.ndvi_mean == pytest.approx(np.mean([1, 2, 11, 12]))


def test_triangle_counts_only_covered_centres(raster: DatasetReader) -> None:
    # Hypotenuse y = x + 69, chosen so that no pixel centre lies on an edge.
    triangle = {"type": "Polygon", "coordinates": [[[0, 100], [31, 100], [0, 69], [0, 100]]]}
    stats = parcel_statistics(raster, triangle)
    assert stats is not None
    # Inside: row 0 columns 0-2, row 1 columns 0-1, row 2 column 0.
    assert stats.n_pixels == 6
    assert stats.ndvi_mean == pytest.approx(np.mean([0, 1, 2, 10, 11, 20]))


def test_nan_pixels_lower_the_valid_ratio() -> None:
    values = VALUES.copy()
    values[3, 2] = np.nan
    values[4, 4] = np.nan
    for dataset in open_raster(values):
        stats = parcel_statistics(dataset, box(20, 40, 50, 70))
        assert stats is not None
        assert stats.n_pixels == 9
        assert stats.valid_pixel_ratio == pytest.approx(7 / 9)
        assert stats.ndvi_mean == pytest.approx(np.mean([33, 34, 42, 43, 52, 53, 54]))


def test_fully_masked_parcel_has_no_statistics_but_keeps_its_size() -> None:
    for dataset in open_raster(np.full((10, 10), np.nan, dtype=np.float32)):
        stats = parcel_statistics(dataset, box(20, 40, 50, 70))
        assert stats is not None
        assert (stats.ndvi_mean, stats.ndvi_median, stats.ndvi_std) == (None, None, None)
        assert (stats.valid_pixel_ratio, stats.n_pixels) == (0.0, 9)


def test_parcel_smaller_than_a_pixel_returns_none_and_logs(
    raster: DatasetReader, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="parcelvigor.zonal")
    # 4 m square inside pixel (0, 0) that does not reach its centre (5, 95).
    assert parcel_statistics(raster, box(0.5, 96, 4.5, 99.5), label="parcel 42") is None
    assert "parcel 42 contains no pixel centre" in caplog.text


def test_small_parcel_covering_a_pixel_centre_is_measured(raster: DatasetReader) -> None:
    stats = parcel_statistics(raster, box(3, 93, 7, 97))
    assert stats is not None
    assert (stats.n_pixels, stats.ndvi_mean) == (1, 0.0)


def test_parcel_partly_outside_the_raster(raster: DatasetReader) -> None:
    # Two columns west of the raster and two inside (columns 0 and 1), one row.
    stats = parcel_statistics(raster, box(-20, 90, 20, 100))
    assert stats is not None
    assert stats.n_pixels == 4
    assert stats.valid_pixel_ratio == 0.5
    assert stats.ndvi_mean == pytest.approx(0.5)


def test_parcel_entirely_outside_the_raster(raster: DatasetReader) -> None:
    stats = parcel_statistics(raster, box(200, 200, 240, 240))
    assert stats is not None
    assert stats.valid_pixel_ratio == 0.0


def test_multipolygon_parts_are_all_counted(raster: DatasetReader) -> None:
    multi = {
        "type": "MultiPolygon",
        "coordinates": [box(0, 90, 10, 100)["coordinates"], box(90, 0, 100, 10)["coordinates"]],
    }
    stats = parcel_statistics(raster, multi)
    assert stats is not None
    assert stats.n_pixels == 2
    assert stats.ndvi_mean == pytest.approx((0 + 99) / 2)


def test_parcel_with_a_hole(raster: DatasetReader) -> None:
    outer = [[0, 70], [30, 70], [30, 100], [0, 100], [0, 70]]
    hole = [[10, 80], [20, 80], [20, 90], [10, 90], [10, 80]]
    stats = parcel_statistics(raster, {"type": "Polygon", "coordinates": [outer, hole]})
    assert stats is not None
    assert stats.n_pixels == 8
    assert stats.ndvi_mean == pytest.approx(np.mean([0, 1, 2, 10, 12, 20, 21, 22]))


def test_pixel_window_snaps_outwards() -> None:
    window = pixel_window(TRANSFORM, (12, 41, 38, 69))
    assert window == Window(1, 3, 3, 3)


def test_pixel_window_is_never_empty() -> None:
    assert pixel_window(TRANSFORM, (20, 50, 20, 50)) == Window(2, 5, 1, 1)


def test_read_window_fills_outside_with_nan(raster: DatasetReader) -> None:
    values = read_window(raster, Window(-1, -1, 3, 2))
    assert np.isnan(values[0]).all()
    assert np.isnan(values[1, 0])
    assert values[1, 1:].tolist() == [0.0, 1.0]


def test_geometry_bounds_of_a_multipolygon() -> None:
    multi = {
        "type": "MultiPolygon",
        "coordinates": [box(0, 0, 1, 1)["coordinates"], box(5, -3, 6, 2)["coordinates"]],
    }
    assert geometry_bounds(multi) == (0, -3, 6, 2)


def test_geometry_bounds_of_an_empty_geometry() -> None:
    with pytest.raises(ValueError, match="no coordinates"):
        geometry_bounds({"type": "Polygon", "coordinates": []})


def test_summarise_uses_population_standard_deviation() -> None:
    stats = summarise(np.array([1, 3], dtype=np.float32))
    assert stats.ndvi_std == pytest.approx(1.0)
