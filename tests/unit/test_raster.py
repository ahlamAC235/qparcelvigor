# SPDX-License-Identifier: GPL-2.0-or-later
"""Reading a synthetic scene over the parcels' extent."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

from parcelvigor.errors import RasterReadError
from parcelvigor.raster import open_scene_ndvi
from parcelvigor.stac import SceneRef
from tests.synthetic import grid_around, with_local_assets, write_band, write_scene

# Parcels' extent in UTM 31N, roughly the size of a small commune corner.
EXTENT = (450_000.0, 5_365_000.0, 450_400.0, 5_365_300.0)

SCENE = SceneRef(
    scene_id="S2A_TEST_20250601_0_L2A",
    acquired_on=date(2025, 6, 1),
    cloud_cover=5.0,
    item_url=None,
    red_href="unused",
    nir_href="unused",
    scl_href="unused",
)


def test_ndvi_is_computed_over_the_extent_plus_a_margin(tmp_path: Path) -> None:
    scene = with_local_assets(SCENE, write_scene(tmp_path, EXTENT, red_dn=1000, nir_dn=3000))
    requested: list[int] = []

    def extent(epsg: int) -> tuple[float, float, float, float]:
        requested.append(epsg)
        return EXTENT

    with open_scene_ndvi(scene, extent) as ndvi:
        assert ndvi is not None
        assert requested == [32631]
        assert ndvi.crs.to_epsg() == 32631
        # 400 m x 300 m at 10 m, plus one pixel on each side.
        assert (ndvi.width, ndvi.height) == (42, 32)
        assert (ndvi.bounds.left, ndvi.bounds.top) == (EXTENT[0] - 10, EXTENT[3] + 10)
        values = ndvi.read(1)
    assert values == pytest.approx(np.full(values.shape, 0.5))


def test_scl_classes_are_resampled_onto_the_10m_grid(tmp_path: Path) -> None:
    def cloud_on_west_half(scl: npt.NDArray[np.uint8]) -> None:
        scl[:, : scl.shape[1] // 2] = 9

    files = write_scene(tmp_path, EXTENT, 1000, 3000, paint_scl=cloud_on_west_half)
    scene = with_local_assets(SCENE, files)
    (west, _), width, _ = grid_around(EXTENT)
    cloud_edge_x = west + (width // 2 // 2) * 20  # SCL column boundary, in metres

    with open_scene_ndvi(scene, lambda epsg: EXTENT) as ndvi:
        assert ndvi is not None
        values = ndvi.read(1)
        xs = ndvi.transform.c + (np.arange(ndvi.width) + 0.5) * ndvi.transform.a
    cloudy_columns = xs < cloud_edge_x
    assert np.isnan(values[:, cloudy_columns]).all()
    assert values[:, ~cloudy_columns] == pytest.approx(0.5)


def test_scene_that_does_not_cover_the_parcels_yields_none(tmp_path: Path) -> None:
    scene = with_local_assets(SCENE, write_scene(tmp_path, EXTENT, 1000, 3000))
    far_away = (600_000.0, 5_000_000.0, 600_100.0, 5_000_100.0)
    with open_scene_ndvi(scene, lambda epsg: far_away) as ndvi:
        assert ndvi is None


def test_no_parcels_in_the_scene_crs_yields_none(tmp_path: Path) -> None:
    scene = with_local_assets(SCENE, write_scene(tmp_path, EXTENT, 1000, 3000))
    with open_scene_ndvi(scene, lambda epsg: None) as ndvi:
        assert ndvi is None


def test_reflectance_offset_of_the_scene_is_applied(tmp_path: Path) -> None:
    files = write_scene(tmp_path, EXTENT, red_dn=2000, nir_dn=4000)
    scene = with_local_assets(SCENE, files)
    scene = SceneRef(**{**scene.__dict__, "reflectance_offset": -0.1})
    with open_scene_ndvi(scene, lambda epsg: EXTENT) as ndvi:
        assert ndvi is not None
        assert ndvi.read(1) == pytest.approx(0.5)


def test_unreadable_asset_raises_raster_read_error(tmp_path: Path) -> None:
    scene = with_local_assets(SCENE, write_scene(tmp_path, EXTENT, 1000, 3000))
    broken = SceneRef(**{**scene.__dict__, "red_href": str(tmp_path / "missing.tif")})
    with (
        pytest.raises(RasterReadError, match="Cannot open"),
        open_scene_ndvi(broken, lambda epsg: EXTENT),
    ):
        pass


def test_bands_on_different_grids_are_refused(tmp_path: Path) -> None:
    red, _, scl = write_scene(tmp_path, EXTENT, 1000, 3000)
    (west, north), width, height = grid_around(EXTENT)
    shifted = write_band(
        tmp_path / "B08_shifted.tif",
        np.full((height, width), 3000, dtype=np.uint16),
        (west + 5, north),
        10.0,
    )
    scene = with_local_assets(SCENE, (red, shifted, scl))
    with (
        pytest.raises(RasterReadError, match="not on the same grid"),
        open_scene_ndvi(scene, lambda epsg: EXTENT),
    ):
        pass
