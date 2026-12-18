# SPDX-License-Identifier: GPL-2.0-or-later
"""From a date range to NDVI observations in the database.

``run`` searches the scenes covering the parcels, computes the masked NDVI of
each scene over the parcels' extent, measures every parcel and upserts the
results. Each scene is committed on its own, so an interrupted run keeps the
scenes already done. Every write is an ``INSERT ... ON CONFLICT DO UPDATE``
keyed on the natural identifiers, so running the same range twice leaves the
tables exactly as after the first run.
"""

from __future__ import annotations

import functools
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import psycopg
import rasterio
from psycopg import sql
from rasterio.io import DatasetReader

from parcelvigor.config import Settings
from parcelvigor.db import execute_batches, table
from parcelvigor.errors import ParcelVigorError, PipelineCancelledError
from parcelvigor.raster import GDAL_HTTP_OPTIONS, open_scene_ndvi
from parcelvigor.stac import BoundingBox, SceneRef, search_scenes
from parcelvigor.zonal import Bounds, geometry_bounds, parcel_statistics

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]
CancelCheck = Callable[[], bool]
SceneSource = Callable[[BoundingBox, date, date, float], list[SceneRef]]
ParcelGeometry = tuple[int, dict[str, Any]]

# How often, in parcels, a long scene checks whether it should stop.
_CANCEL_CHECK_INTERVAL = 200


@dataclass
class PipelineReport:
    """Outcome of :func:`run`.

    Attributes:
        scenes_found: Scenes returned by the catalogue.
        scenes_processed: Scenes read and written to the database.
        scenes_skipped: Scenes that did not overlap the parcels.
        observations_written: Rows inserted or updated in ndvi_observations.
        parcel_ids: Parcels with at least one observation written.
    """

    scenes_found: int = 0
    scenes_processed: int = 0
    scenes_skipped: int = 0
    observations_written: int = 0
    parcel_ids: set[int] = field(default_factory=set)

    @property
    def parcels_measured(self) -> int:
        """Number of distinct parcels with at least one observation written."""
        return len(self.parcel_ids)


def _never_cancelled() -> bool:
    return False


def _no_progress(fraction: float, message: str) -> None:
    logger.debug("%3.0f %% %s", fraction * 100, message)


def parcels_bbox_wgs84(
    conn: psycopg.Connection[Any], schema: str, commune_code: str | None
) -> BoundingBox | None:
    """Bounding box of the parcels in WGS84, for the catalogue search.

    Args:
        conn: Open connection.
        schema: Schema holding the parcels.
        commune_code: Restrict to one commune, or None for every parcel.

    Returns:
        ``(west, south, east, north)`` in degrees, or None without parcels.
    """
    query = sql.SQL(
        "SELECT ST_XMin(e), ST_YMin(e), ST_XMax(e), ST_YMax(e) FROM ("
        "SELECT ST_Extent(ST_Transform(geom, 4326)) AS e FROM {parcels} "
        "WHERE %(commune)s::text IS NULL OR commune_code = %(commune)s) AS extent"
    ).format(parcels=table(schema, "parcels"))
    row = conn.execute(query, {"commune": commune_code}).fetchone()
    if row is None or row[0] is None:
        return None
    return (float(row[0]), float(row[1]), float(row[2]), float(row[3]))


def parcel_geometries(
    conn: psycopg.Connection[Any], schema: str, epsg: int, commune_code: str | None
) -> list[ParcelGeometry]:
    """Parcel geometries reprojected to a scene's CRS by PostGIS.

    Args:
        conn: Open connection.
        schema: Schema holding the parcels.
        epsg: Target CRS, the UTM zone of the scene.
        commune_code: Restrict to one commune, or None for every parcel.

    Returns:
        ``(parcel_id, GeoJSON geometry)`` pairs, ordered by id.
    """
    query = sql.SQL(
        "SELECT id, ST_AsGeoJSON(ST_Transform(geom, %(epsg)s)) FROM {parcels} "
        "WHERE %(commune)s::text IS NULL OR commune_code = %(commune)s ORDER BY id"
    ).format(parcels=table(schema, "parcels"))
    rows = conn.execute(query, {"epsg": epsg, "commune": commune_code}).fetchall()
    return [(int(parcel_id), json.loads(geojson)) for parcel_id, geojson in rows]


def _union_bounds(geometries: list[ParcelGeometry]) -> Bounds | None:
    if not geometries:
        return None
    boxes = [geometry_bounds(geometry) for _, geometry in geometries]
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def measure_parcels(
    ndvi: DatasetReader,
    scene_id: str,
    geometries: list[ParcelGeometry],
    is_cancelled: CancelCheck = _never_cancelled,
) -> list[tuple[Any, ...]]:
    """Zonal statistics of every parcel over one scene.

    Args:
        ndvi: Masked NDVI raster of the scene.
        scene_id: Identifier written with each row.
        geometries: Parcels in the raster CRS.
        is_cancelled: Polled every few hundred parcels.

    Returns:
        Rows for ndvi_observations. Parcels with no pixel centre, or with no
        valid pixel at all (fully clouded, outside the scene), are left out.

    Raises:
        PipelineCancelledError: ``is_cancelled`` returned True.
    """
    rows: list[tuple[Any, ...]] = []
    for position, (parcel_id, geometry) in enumerate(geometries):
        if position % _CANCEL_CHECK_INTERVAL == 0 and is_cancelled():
            raise PipelineCancelledError("Cancelled while measuring parcels.")
        stats = parcel_statistics(ndvi, geometry, label=f"parcel {parcel_id}")
        if stats is None or stats.valid_pixel_ratio == 0:
            continue
        rows.append(
            (
                parcel_id,
                scene_id,
                stats.ndvi_mean,
                stats.ndvi_median,
                stats.ndvi_std,
                stats.valid_pixel_ratio,
                stats.n_pixels,
            )
        )
    return rows


def write_scene(
    conn: psycopg.Connection[Any],
    schema: str,
    scene: SceneRef,
    observations: list[tuple[Any, ...]],
    batch_size: int,
) -> int:
    """Upsert a scene and its observations in one transaction, then commit.

    Args:
        conn: Open connection.
        schema: Target schema.
        scene: The scene.
        observations: Rows from :func:`measure_parcels`.
        batch_size: Rows per round trip.

    Returns:
        The number of observations written.
    """
    scene_statement = sql.SQL(
        "INSERT INTO {scenes} (scene_id, acquired_on, cloud_cover, item_url) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT (scene_id) DO UPDATE SET "
        "acquired_on = EXCLUDED.acquired_on, cloud_cover = EXCLUDED.cloud_cover, "
        "item_url = EXCLUDED.item_url"
    ).format(scenes=table(schema, "scenes"))
    observation_statement = sql.SQL(
        "INSERT INTO {observations} (parcel_id, scene_id, ndvi_mean, ndvi_median, ndvi_std, "
        "valid_pixel_ratio, n_pixels) VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (parcel_id, scene_id) DO UPDATE SET "
        "ndvi_mean = EXCLUDED.ndvi_mean, ndvi_median = EXCLUDED.ndvi_median, "
        "ndvi_std = EXCLUDED.ndvi_std, valid_pixel_ratio = EXCLUDED.valid_pixel_ratio, "
        "n_pixels = EXCLUDED.n_pixels"
    ).format(observations=table(schema, "ndvi_observations"))
    with conn.transaction():
        conn.execute(
            scene_statement,
            (scene.scene_id, scene.acquired_on, scene.cloud_cover, scene.item_url),
        )
        written = execute_batches(conn, observation_statement, observations, batch_size)
    # transaction() only opens a savepoint when the connection is already
    # inside a transaction (any earlier SELECT starts one), so the commit
    # that makes each scene durable has to be explicit.
    conn.commit()
    return written


def default_scene_source(settings: Settings) -> SceneSource:
    """STAC search configured from the settings.

    Args:
        settings: Settings providing the catalogue URL, collection and retries.

    Returns:
        A function with the signature expected by :func:`run`.
    """
    return functools.partial(
        search_scenes,
        stac_url=settings.stac_url,
        collection=settings.stac_collection,
        retries=settings.http_retries,
    )


@dataclass
class _SceneContext:
    conn: psycopg.Connection[Any]
    settings: Settings
    commune_code: str | None
    is_cancelled: CancelCheck
    geometries_by_epsg: dict[int, list[ParcelGeometry]] = field(default_factory=dict)

    def geometries(self, epsg: int) -> list[ParcelGeometry]:
        # Scenes of a commune share one or two UTM zones: reproject once per zone.
        if epsg not in self.geometries_by_epsg:
            self.geometries_by_epsg[epsg] = parcel_geometries(
                self.conn, self.settings.db_schema, epsg, self.commune_code
            )
        return self.geometries_by_epsg[epsg]


def _process_scene(context: _SceneContext, scene: SceneRef, report: PipelineReport) -> None:
    def extent(epsg: int) -> Bounds | None:
        return _union_bounds(context.geometries(epsg))

    with open_scene_ndvi(scene, extent) as ndvi:
        if ndvi is None:
            report.scenes_skipped += 1
            return
        geometries = context.geometries(ndvi.crs.to_epsg())
        rows = measure_parcels(ndvi, scene.scene_id, geometries, context.is_cancelled)
    written = write_scene(
        context.conn, context.settings.db_schema, scene, rows, context.settings.batch_size
    )
    report.scenes_processed += 1
    report.observations_written += written
    report.parcel_ids.update(row[0] for row in rows)
    logger.info("%s (%s): %d parcels measured", scene.scene_id, scene.acquired_on, written)


def run(
    conn: psycopg.Connection[Any],
    settings: Settings,
    start: date,
    end: date,
    *,
    commune_code: str | None = None,
    scene_source: SceneSource | None = None,
    on_progress: ProgressCallback | None = None,
    is_cancelled: CancelCheck | None = None,
) -> PipelineReport:
    """Compute and store the NDVI statistics of the parcels for a date range.

    Args:
        conn: Open connection.
        settings: Settings (schema, cloud threshold, batch size, catalogue).
        start: First acquisition date, included.
        end: Last acquisition date, included.
        commune_code: Restrict to one commune, or None for every parcel.
        scene_source: Function returning the scenes for
            ``(bbox, start, end, max_cloud)``. Defaults to the STAC search
            configured by ``settings``; tests pass recorded scenes.
        on_progress: Called with a fraction in [0, 1] and a message.
        is_cancelled: Polled between scenes and during long scenes.

    Returns:
        Counts of what was done.

    Raises:
        ParcelVigorError: No parcel matches, or a step failed.
        PipelineCancelledError: ``is_cancelled`` returned True. Scenes
            finished before that point stay committed.
    """
    if end < start:
        raise ParcelVigorError(f"End date {end} is before start date {start}.")
    progress = on_progress or _no_progress
    cancelled = is_cancelled or _never_cancelled
    bbox = parcels_bbox_wgs84(conn, settings.db_schema, commune_code)
    if bbox is None:
        where = f"commune {commune_code}" if commune_code else "the database"
        raise ParcelVigorError(f"No parcel found for {where}; run load-parcels first.")

    progress(0.0, "Searching scenes")
    scenes = (scene_source or default_scene_source(settings))(bbox, start, end, settings.max_cloud)
    report = PipelineReport(scenes_found=len(scenes))
    context = _SceneContext(conn, settings, commune_code, cancelled)
    try:
        with rasterio.Env(**GDAL_HTTP_OPTIONS):
            for index, scene in enumerate(scenes):
                if cancelled():
                    raise PipelineCancelledError(
                        f"Cancelled after {report.scenes_processed} of {len(scenes)} scenes."
                    )
                _process_scene(context, scene, report)
                progress((index + 1) / len(scenes), f"{scene.scene_id} done")
    except PipelineCancelledError as exc:
        exc.partial_report = report
        raise
    progress(1.0, "Finished")
    logger.info(
        "%d scenes processed, %d skipped, %d observations for %d parcels",
        report.scenes_processed,
        report.scenes_skipped,
        report.observations_written,
        report.parcels_measured,
    )
    return report
