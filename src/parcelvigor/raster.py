# SPDX-License-Identifier: GPL-2.0-or-later
"""Reading the part of a Sentinel-2 scene that covers the parcels.

For each scene the red, near-infrared and SCL bands are read once, over the
bounding box of the parcels only (a commune is a few hundred pixels across,
a tile 10980). The masked NDVI is kept in an in-memory GeoTIFF on which
:func:`parcelvigor.zonal.parcel_statistics` then makes one small windowed read
per parcel. Reading each parcel straight from the remote COGs would mean
thousands of HTTP range requests per scene.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager

import numpy as np
import numpy.typing as npt
import rasterio
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.io import DatasetReader, MemoryFile
from rasterio.windows import Window, from_bounds
from rasterio.windows import bounds as window_bounds
from rasterio.windows import transform as window_transform

from parcelvigor.errors import RasterReadError
from parcelvigor.ndvi import apply_mask, build_valid_mask, compute_ndvi
from parcelvigor.stac import SceneRef
from parcelvigor.zonal import Bounds, pixel_window

logger = logging.getLogger(__name__)

# One pixel of margin around the parcels, so that a parcel touching the edge
# of the bounding box still gets the pixel whose centre is just outside.
_MARGIN_PIXELS = 1

# GDAL options for reading public COGs over HTTP: no directory listing
# (one request saved per file), no request signing, bounded retries.
GDAL_HTTP_OPTIONS = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "AWS_NO_SIGN_REQUEST": "YES",
    "GDAL_HTTP_MAX_RETRY": "3",
    "GDAL_HTTP_RETRY_DELAY": "2",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.tiff",
}

ExtentProvider = Callable[[int], Bounds | None]


def _open(href: str) -> DatasetReader:
    try:
        return rasterio.open(href)
    except RasterioError as exc:
        raise RasterReadError(f"Cannot open {href}: {exc}") from exc


def _aoi_window(dataset: DatasetReader, bounds: Bounds) -> Window | None:
    window = pixel_window(dataset.transform, bounds)
    col_off = max(int(window.col_off) - _MARGIN_PIXELS, 0)
    row_off = max(int(window.row_off) - _MARGIN_PIXELS, 0)
    col_stop = min(int(window.col_off + window.width) + _MARGIN_PIXELS, dataset.width)
    row_stop = min(int(window.row_off + window.height) + _MARGIN_PIXELS, dataset.height)
    if col_stop <= col_off or row_stop <= row_off:
        return None
    return Window(col_off, row_off, col_stop - col_off, row_stop - row_off)


def _read_band(
    dataset: DatasetReader, window: Window, shape: tuple[int, int] | None = None
) -> npt.NDArray[np.generic]:
    try:
        return dataset.read(1, window=window, out_shape=shape, resampling=Resampling.nearest)
    except RasterioError as exc:
        raise RasterReadError(f"Cannot read {dataset.name}: {exc}") from exc


def _masked_ndvi(
    scene: SceneRef,
    red: DatasetReader,
    nir: DatasetReader,
    scl: DatasetReader,
    window: Window,
) -> npt.NDArray[np.float32]:
    if nir.transform != red.transform or nir.crs != red.crs:
        raise RasterReadError(f"{scene.scene_id}: red and nir bands are not on the same grid")
    shape = (int(window.height), int(window.width))
    # SCL is a 20 m band. It is read over exactly the same ground extent and
    # resampled to the 10 m grid with nearest neighbour, which keeps class
    # codes intact.
    area = window_bounds(window, red.transform)
    scl_window = from_bounds(*area, transform=scl.transform)
    ndvi = compute_ndvi(
        _read_band(red, window),
        _read_band(nir, window),
        scale=scene.reflectance_scale,
        offset=scene.reflectance_offset,
    )
    return apply_mask(ndvi, build_valid_mask(_read_band(scl, scl_window, shape)))


@contextmanager
def open_scene_ndvi(
    scene: SceneRef, parcels_extent: ExtentProvider
) -> Iterator[DatasetReader | None]:
    """Compute the masked NDVI of a scene over the parcels' extent.

    Args:
        scene: The scene to read.
        parcels_extent: Called with the EPSG code of the scene; returns the
            bounding box of the parcels in that CRS, or None if there are
            no parcels. The CRS of a scene is only known once its first
            band is open, hence the callback.

    Yields:
        An in-memory single-band float32 raster (NaN where the pixel is
        unusable) in the scene's CRS, or None when the parcels lie outside
        the scene.

    Raises:
        RasterReadError: An asset cannot be opened or read.
    """
    with ExitStack() as stack:
        red = stack.enter_context(_open(scene.red_href))
        epsg = red.crs.to_epsg() if red.crs else None
        if epsg is None:
            raise RasterReadError(f"{scene.scene_id}: the red band has no EPSG code")
        extent = parcels_extent(epsg)
        window = _aoi_window(red, extent) if extent else None
        if window is None:
            logger.info("%s does not cover the parcels, skipped", scene.scene_id)
            yield None
            return
        nir = stack.enter_context(_open(scene.nir_href))
        scl = stack.enter_context(_open(scene.scl_href))
        ndvi = _masked_ndvi(scene, red, nir, scl, window)
        memory = stack.enter_context(MemoryFile())
        profile = {
            "driver": "GTiff",
            "width": ndvi.shape[1],
            "height": ndvi.shape[0],
            "count": 1,
            "dtype": "float32",
            "crs": red.crs,
            "transform": window_transform(window, red.transform),
            "nodata": float("nan"),
        }
        with memory.open(**profile) as writer:
            writer.write(ndvi, 1)
        yield stack.enter_context(memory.open())
