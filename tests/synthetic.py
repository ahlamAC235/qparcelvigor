# SPDX-License-Identifier: GPL-2.0-or-later
"""Tiny Sentinel-2-like GeoTIFFs generated on the fly for tests.

They mimic the real layout where it matters: 10 m red and near-infrared
bands, a 20 m SCL band on a grid sharing the same origin, uint16 digital
numbers with 0 as nodata, a UTM CRS. Each file is a few kilobytes.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import numpy.typing as npt
import rasterio
from rasterio.transform import from_origin

from parcelvigor.stac import SceneRef

UTM_31N = "EPSG:32631"
Bounds = tuple[float, float, float, float]
SclPainter = Callable[[npt.NDArray[np.uint8]], None]


def write_band(
    path: Path,
    values: npt.NDArray[np.generic],
    origin: tuple[float, float],
    pixel_size: float,
    crs: str = UTM_31N,
) -> Path:
    """Write a single-band GeoTIFF with 0 as nodata."""
    height, width = values.shape
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype=values.dtype,
        crs=crs,
        transform=from_origin(origin[0], origin[1], pixel_size, pixel_size),
        nodata=0,
    ) as dataset:
        dataset.write(values, 1)
    return path


def grid_around(bounds: Bounds, margin: float = 100.0) -> tuple[tuple[float, float], int, int]:
    """Origin and 10 m size of a grid covering the bounds, aligned on 20 m."""
    west = math.floor((bounds[0] - margin) / 20) * 20
    north = math.ceil((bounds[3] + margin) / 20) * 20
    east = math.ceil((bounds[2] + margin) / 20) * 20
    south = math.floor((bounds[1] - margin) / 20) * 20
    return (west, north), int((east - west) / 10), int((north - south) / 10)


def write_scene(
    directory: Path,
    bounds: Bounds,
    red_dn: int,
    nir_dn: int,
    scl_code: int = 4,
    paint_scl: SclPainter | None = None,
    crs: str = UTM_31N,
) -> tuple[Path, Path, Path]:
    """Write uniform red, nir and SCL bands covering the bounds."""
    directory.mkdir(parents=True, exist_ok=True)
    origin, width, height = grid_around(bounds)
    red = np.full((height, width), red_dn, dtype=np.uint16)
    nir = np.full((height, width), nir_dn, dtype=np.uint16)
    scl = np.full((height // 2, width // 2), scl_code, dtype=np.uint8)
    if paint_scl is not None:
        paint_scl(scl)
    return (
        write_band(directory / "B04.tif", red, origin, 10.0, crs),
        write_band(directory / "B08.tif", nir, origin, 10.0, crs),
        write_band(directory / "SCL.tif", scl, origin, 20.0, crs),
    )


def with_local_assets(scene: SceneRef, files: tuple[Path, Path, Path]) -> SceneRef:
    """The same scene, reading its bands from local files."""
    red, nir, scl = files
    return dataclasses.replace(scene, red_href=str(red), nir_href=str(nir), scl_href=str(scl))
