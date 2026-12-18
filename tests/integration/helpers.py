# SPDX-License-Identifier: GPL-2.0-or-later
"""Small helpers shared by the integration tests."""

from __future__ import annotations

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
