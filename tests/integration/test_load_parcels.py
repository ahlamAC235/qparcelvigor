# SPDX-License-Identifier: GPL-2.0-or-later
"""Loading the Etalab-style fixture into a real database."""

from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

import psycopg
import pytest

from parcelvigor.cadastre import load_parcels, refresh_management_units
from parcelvigor.errors import DatabaseError


def fixture_path(test_data: Path) -> Path:
    return test_data / "parcels_77022_sample.geojson"


def test_first_load_inserts_valid_and_repairable_parcels(
    conn: psycopg.Connection[Any], schema: str, test_data: Path
) -> None:
    report = load_parcels(conn, fixture_path(test_data), "77022", schema=schema, batch_size=4)

    assert (report.inserted, report.updated, report.rejected) == (7, 0, 4)
    reasons = " | ".join(report.rejections)
    assert "parcel 770220000A0005: geometry has no polygonal part after repair" in reasons
    assert "770220000A0006: geometry is LineString" in reasons
    assert "belongs to commune 77023" in reasons
    assert "<no id>" in reasons


def test_rows_are_normalised_and_sections_derived(
    conn: psycopg.Connection[Any], schema: str, test_data: Path
) -> None:
    load_parcels(conn, fixture_path(test_data), "77022", schema=schema)

    rows = conn.execute(
        "SELECT section_code, count(*), bool_and(ST_SRID(geom) = 2154), "
        "bool_and(ST_IsValid(geom)), bool_and(area_m2 > 0) "
        "FROM parcels GROUP BY section_code ORDER BY section_code"
    ).fetchall()
    assert rows == [("0000A", 4, True, True, True), ("0000B", 3, True, True, True)]


def test_second_load_updates_instead_of_duplicating(
    conn: psycopg.Connection[Any], schema: str, test_data: Path
) -> None:
    load_parcels(conn, fixture_path(test_data), "77022", schema=schema)
    first_ids = conn.execute("SELECT source_id, id FROM parcels ORDER BY 1").fetchall()

    report = load_parcels(conn, fixture_path(test_data), "77022", schema=schema)

    assert (report.inserted, report.updated, report.rejected) == (0, 7, 4)
    assert conn.execute("SELECT source_id, id FROM parcels ORDER BY 1").fetchall() == first_ids


def test_gzipped_file_loads_the_same_parcels(
    conn: psycopg.Connection[Any], schema: str, test_data: Path, tmp_path: Path
) -> None:
    packed = tmp_path / "cadastre-77022-parcelles.json.gz"
    packed.write_bytes(gzip.compress(fixture_path(test_data).read_bytes()))

    report = load_parcels(conn, packed, "77022", schema=schema)

    assert report.inserted == 7


def test_load_is_committed_and_units_can_be_refreshed(
    conn: psycopg.Connection[Any], schema: str, test_data: Path, test_dsn: str
) -> None:
    load_parcels(conn, fixture_path(test_data), "77022", schema=schema)
    conn.commit()

    with psycopg.connect(test_dsn) as other:
        count = other.execute(f'SELECT count(*) FROM "{schema}".parcels').fetchone()
    assert count == (7,)
    assert refresh_management_units(conn, schema) == 2


def test_other_commune_loads_only_its_own_parcel(
    conn: psycopg.Connection[Any], schema: str, test_data: Path
) -> None:
    report = load_parcels(conn, fixture_path(test_data), "77023", schema=schema)
    assert (report.inserted, report.rejected) == (1, 10)


def test_unknown_schema_fails_cleanly(conn: psycopg.Connection[Any], test_data: Path) -> None:
    with pytest.raises(DatabaseError, match="Has init-db been run"):
        load_parcels(conn, fixture_path(test_data), "77022", schema="no_such_schema")
