# SPDX-License-Identifier: GPL-2.0-or-later
"""Small helpers shared by the integration tests."""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg


def insert_parcel(
    conn: psycopg.Connection[Any],
    source_id: str,
    wkt: str,
    srid: int = 2154,
    commune_code: str = "77022",
    section_code: str = "0000A",
) -> int:
    """Insert one parcel from WKT and return its id."""
    row = conn.execute(
        "INSERT INTO parcels (source_id, commune_code, section_code, geom) "
        "VALUES (%s, %s, %s, ST_GeomFromText(%s, %s)) RETURNING id",
        (source_id, commune_code, section_code, wkt, srid),
    ).fetchone()
    assert row is not None
    return int(row[0])


def square_wkt(x: float, y: float, size: float) -> str:
    """WKT of an axis-aligned square whose lower-left corner is (x, y)."""
    return f"POLYGON(({x} {y}, {x + size} {y}, {x + size} {y + size}, {x} {y + size}, {x} {y}))"


# Hand-made reporting dataset, shared with the plugin tests. Every expected
# value in tests/integration/test_reporting.py can be checked by hand from it.
SCENES = {
    "S24_MAR": date(2024, 3, 15),  # before the April-September season
    "S24_MAY": date(2024, 5, 10),
    "S24_JUL": date(2024, 7, 10),
    "S24_AUG": date(2024, 8, 20),
    "S25_MAY": date(2025, 5, 12),
    "S25_JUL": date(2025, 7, 12),
    "S25_AUG": date(2025, 8, 22),
    "S25_OCT": date(2025, 10, 1),  # after the season
}

# parcel -> scene -> (ndvi_median, valid_pixel_ratio)
DATASET: dict[str, dict[str, tuple[float, float]]] = {
    # 2024: median(0.8, 0.7, 0.9) = 0.8, March ignored.
    # 2025: median(0.60, 0.62, 0.64) = 0.62. Change -0.18, i.e. -22.5 %.
    "P1": {
        "S24_MAR": (0.1, 1.0),
        "S24_MAY": (0.8, 1.0),
        "S24_JUL": (0.7, 1.0),
        "S24_AUG": (0.9, 1.0),
        "S25_MAY": (0.60, 1.0),
        "S25_JUL": (0.62, 1.0),
        "S25_AUG": (0.64, 1.0),
    },
    # 0.5 -> median(0.45, 0.44, 0.46) = 0.45: -10 %. October ignored.
    "P2": {
        "S24_MAY": (0.5, 1.0),
        "S24_JUL": (0.5, 1.0),
        "S24_AUG": (0.5, 1.0),
        "S25_MAY": (0.45, 1.0),
        "S25_JUL": (0.44, 1.0),
        "S25_AUG": (0.46, 0.9),
        "S25_OCT": (0.95, 1.0),
    },
    # 0.6 -> 2025 median(0.57, 0.6) = 0.585: -2.5 %. The 0.3 observation is
    # cloudy (40 % valid) and ignored; with it the median would be 0.57.
    "P3": {
        "S24_MAY": (0.6, 1.0),
        "S24_JUL": (0.6, 1.0),
        "S25_MAY": (0.3, 0.4),
        "S25_JUL": (0.57, 1.0),
        "S25_AUG": (0.6, 0.5),
    },
    # 2025 only: no year-on-year change.
    "P4": {"S25_JUL": (0.7, 1.0)},
    # 0.5 -> 0.375: exactly -25 %, to test the strict threshold.
    "P5": {"S24_JUL": (0.5, 1.0), "S25_JUL": (0.375, 1.0)},
    # Previous NDVI of 0 (water): absolute change only.
    "P6": {"S24_JUL": (0.0, 1.0), "S25_JUL": (0.125, 1.0)},
}


def insert_reporting_dataset(conn: psycopg.Connection[Any]) -> dict[str, int]:
    """Insert DATASET into the current schema and return parcel ids by name."""
    ids = {}
    for index, name in enumerate(DATASET):
        source_id = f"770220000A{index + 1:04d}"
        wkt = square_wkt(663_000 + 200 * index, 6_814_000, 100)
        ids[name] = insert_parcel(conn, source_id, wkt)
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO scenes (scene_id, acquired_on, cloud_cover) VALUES (%s, %s, 5)",
            list(SCENES.items()),
        )
        cursor.executemany(
            "INSERT INTO ndvi_observations (parcel_id, scene_id, ndvi_mean, ndvi_median, "
            "ndvi_std, valid_pixel_ratio, n_pixels) VALUES (%s, %s, %s, %s, 0.01, %s, 100)",
            [
                (ids[name], scene_id, median, median, ratio)
                for name, observations in DATASET.items()
                for scene_id, (median, ratio) in observations.items()
            ],
        )
    conn.commit()
    return ids
