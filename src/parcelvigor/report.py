# SPDX-License-Identifier: GPL-2.0-or-later
"""Reading results back: vigor drops and per-parcel time series.

The arithmetic lives in SQL (``season_ndvi``, ``v_vigor_change``,
``vigor_drop``) so that QGIS, psql and this module all see the same numbers.
This module only queries and formats.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from dataclasses import astuple, dataclass, fields
from datetime import date
from typing import Any, TextIO

import psycopg
from psycopg import sql

from parcelvigor.db import table


@dataclass(frozen=True)
class VigorDrop:
    """A parcel whose seasonal NDVI fell from one year to the next.

    Attributes:
        parcel_id: Database id of the parcel.
        source_id: Cadastral identifier.
        commune_code: INSEE commune code.
        section_code: Prefix and section.
        year: Reference year N.
        ndvi_previous: Seasonal NDVI of year N-1.
        ndvi_season: Seasonal NDVI of year N.
        ndvi_change: ``ndvi_season - ndvi_previous``.
        ndvi_change_pct: Change relative to N-1, in percent (negative for a drop).
        area_m2: Parcel area in square metres.
    """

    parcel_id: int
    source_id: str
    commune_code: str
    section_code: str
    year: int
    ndvi_previous: float
    ndvi_season: float
    ndvi_change: float
    ndvi_change_pct: float
    area_m2: float


@dataclass(frozen=True)
class TimeSeriesPoint:
    """One observation of a parcel.

    Attributes:
        acquired_on: Acquisition date of the scene.
        ndvi_median: Median NDVI of the parcel's valid pixels.
        valid_pixel_ratio: Share of valid pixels, in [0, 1].
        scene_id: STAC item id of the scene.
    """

    acquired_on: date
    ndvi_median: float
    valid_pixel_ratio: float
    scene_id: str


def vigor_drops(
    conn: psycopg.Connection[Any],
    schema: str,
    year: int,
    threshold_percent: float = 15.0,
    *,
    commune_code: str | None = None,
    limit: int | None = None,
) -> list[VigorDrop]:
    """Parcels whose seasonal NDVI dropped by more than a threshold.

    Args:
        conn: Open connection.
        schema: Schema holding the results.
        year: Reference year N, compared with N-1.
        threshold_percent: Minimum relative drop, in percent, in (0, 100].
        commune_code: Restrict to one commune.
        limit: Keep only the largest drops.

    Returns:
        The drops, largest first.
    """
    query = sql.SQL(
        "SELECT parcel_id, source_id, commune_code, section_code, year, ndvi_previous, "
        "ndvi_season, ndvi_change, ndvi_change_pct, area_m2 "
        "FROM {function}(%(threshold)s, %(year)s) "
        "WHERE %(commune)s::text IS NULL OR commune_code = %(commune)s "
        "ORDER BY ndvi_change_pct, parcel_id LIMIT %(limit)s"
    ).format(function=table(schema, "vigor_drop"))
    parameters = {
        "threshold": threshold_percent,
        "year": year,
        "commune": commune_code,
        "limit": limit,
    }
    rows = conn.execute(query, parameters).fetchall()
    return [
        VigorDrop(
            parcel_id=int(row[0]),
            source_id=row[1],
            commune_code=row[2],
            section_code=row[3],
            year=int(row[4]),
            ndvi_previous=float(row[5]),
            ndvi_season=float(row[6]),
            ndvi_change=float(row[7]),
            ndvi_change_pct=float(row[8]),
            area_m2=float(row[9]),
        )
        for row in rows
    ]


def parcel_time_series(
    conn: psycopg.Connection[Any], schema: str, parcel_id: int
) -> list[TimeSeriesPoint]:
    """Every observation of one parcel, oldest first.

    Args:
        conn: Open connection.
        schema: Schema holding the results.
        parcel_id: Database id of the parcel.

    Returns:
        The observations that have a median value.
    """
    query = sql.SQL(
        "SELECT s.acquired_on, o.ndvi_median, o.valid_pixel_ratio, o.scene_id "
        "FROM {observations} AS o JOIN {scenes} AS s ON s.scene_id = o.scene_id "
        "WHERE o.parcel_id = %s AND o.ndvi_median IS NOT NULL "
        "ORDER BY s.acquired_on, o.scene_id"
    ).format(observations=table(schema, "ndvi_observations"), scenes=table(schema, "scenes"))
    rows = conn.execute(query, (parcel_id,)).fetchall()
    return [TimeSeriesPoint(row[0], float(row[1]), float(row[2]), row[3]) for row in rows]


def parcel_geometries_wkb(
    conn: psycopg.Connection[Any], schema: str, parcel_ids: Sequence[int]
) -> dict[int, bytes]:
    """Geometries of some parcels as WKB, in EPSG:2154.

    Args:
        conn: Open connection.
        schema: Schema holding the parcels.
        parcel_ids: Database ids of the parcels.

    Returns:
        WKB by parcel id. Unknown ids are absent.
    """
    query = sql.SQL("SELECT id, ST_AsBinary(geom) FROM {parcels} WHERE id = ANY(%s)").format(
        parcels=table(schema, "parcels")
    )
    rows = conn.execute(query, (list(parcel_ids),)).fetchall()
    return {int(parcel_id): bytes(wkb) for parcel_id, wkb in rows}


_TABLE_COLUMNS = (
    ("source_id", "Parcel", "{}"),
    ("section_code", "Section", "{}"),
    ("ndvi_previous", "NDVI N-1", "{:.3f}"),
    ("ndvi_season", "NDVI N", "{:.3f}"),
    ("ndvi_change_pct", "Change %", "{:+.1f}"),
    ("area_m2", "Area m2", "{:.0f}"),
)


def format_table(drops: Sequence[VigorDrop]) -> str:
    """Render drops as an aligned plain-text table.

    Args:
        drops: Rows to render.

    Returns:
        The table, with a header line and a trailing newline.
    """
    cells = [[title for _, title, _ in _TABLE_COLUMNS]]
    cells += [
        [pattern.format(getattr(drop, name)) for name, _, pattern in _TABLE_COLUMNS]
        for drop in drops
    ]
    widths = [max(len(row[index]) for row in cells) for index in range(len(_TABLE_COLUMNS))]
    lines = [
        "  ".join(cell.rjust(width) for cell, width in zip(row, widths, strict=True))
        for row in cells
    ]
    lines.insert(1, "  ".join("-" * width for width in widths))
    return "\n".join(lines) + "\n"


def write_csv(drops: Sequence[VigorDrop], stream: TextIO) -> None:
    """Write drops as CSV with a header row.

    Args:
        drops: Rows to write.
        stream: Text stream, opened with ``newline=""`` if it is a file.
    """
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow([field.name for field in fields(VigorDrop)])
    writer.writerows(astuple(drop) for drop in drops)
