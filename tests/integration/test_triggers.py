# SPDX-License-Identifier: GPL-2.0-or-later
"""Behaviour of the triggers on parcels and of refresh_management_units()."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import psycopg
import pytest

from tests.integration.helpers import insert_parcel, square_wkt

# Lower-left corner of the test squares, in Lambert-93, near Barbizon.
X0, Y0 = 663_000.0, 6_814_000.0


def parcel_row(conn: psycopg.Connection[Any], parcel_id: int) -> tuple[Any, ...]:
    row = conn.execute(
        "SELECT ST_SRID(geom), GeometryType(geom), ST_IsValid(geom), area_m2 "
        "FROM parcels WHERE id = %s",
        (parcel_id,),
    ).fetchone()
    assert row is not None
    return row


def unit_states(conn: psycopg.Connection[Any]) -> dict[str, bool]:
    rows = conn.execute("SELECT section_code, is_stale FROM management_units").fetchall()
    return dict(rows)


@pytest.mark.usefixtures("schema")
class TestPrepareGeometry:
    def test_lambert93_square_keeps_its_exact_area(self, conn: psycopg.Connection[Any]) -> None:
        parcel_id = insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 100))
        assert parcel_row(conn, parcel_id) == (2154, "MULTIPOLYGON", True, Decimal("10000.00"))

    def test_wgs84_geometry_is_reprojected(self, conn: psycopg.Connection[Any]) -> None:
        wgs84 = square_wkt(2.60, 48.445, 0.001)
        parcel_id = insert_parcel(conn, "770220000A0001", wgs84, srid=4326)
        srid, geometry_type, valid, area = parcel_row(conn, parcel_id)
        assert (srid, geometry_type, valid) == (2154, "MULTIPOLYGON", True)
        # The same square measured on the ellipsoid, for an independent check.
        geodesic = conn.execute(
            "SELECT ST_Area(ST_GeomFromText(%s, 4326)::geography)", (wgs84,)
        ).fetchone()
        assert geodesic is not None
        assert float(area) == pytest.approx(geodesic[0], rel=2e-3)

    def test_self_intersecting_polygon_is_repaired(self, conn: psycopg.Connection[Any]) -> None:
        bowtie = (
            f"POLYGON(({X0} {Y0}, {X0 + 100} {Y0 + 100}, {X0 + 100} {Y0}, "
            f"{X0} {Y0 + 100}, {X0} {Y0}))"
        )
        parcel_id = insert_parcel(conn, "770220000A0001", bowtie)
        srid, geometry_type, valid, area = parcel_row(conn, parcel_id)
        assert (srid, geometry_type, valid) == (2154, "MULTIPOLYGON", True)
        # Two triangles of 100 x 50 / 2 each.
        assert area == Decimal("5000.00")

    def test_zero_area_polygon_is_rejected(self, conn: psycopg.Connection[Any]) -> None:
        flat = f"POLYGON(({X0} {Y0}, {X0 + 50} {Y0}, {X0 + 100} {Y0}, {X0} {Y0}))"
        with pytest.raises(psycopg.errors.RaiseException, match="no polygonal part"):
            insert_parcel(conn, "770220000A0001", flat)

    def test_empty_geometry_is_rejected(self, conn: psycopg.Connection[Any]) -> None:
        with pytest.raises(psycopg.errors.RaiseException, match="no polygonal part"):
            insert_parcel(conn, "770220000A0001", "POLYGON EMPTY")

    def test_line_geometry_is_rejected(self, conn: psycopg.Connection[Any]) -> None:
        line = f"LINESTRING({X0} {Y0}, {X0 + 100} {Y0 + 100})"
        with pytest.raises(psycopg.errors.RaiseException, match="no polygonal part"):
            insert_parcel(conn, "770220000A0001", line)

    def test_missing_srid_is_rejected_with_a_hint(self, conn: psycopg.Connection[Any]) -> None:
        with pytest.raises(psycopg.errors.RaiseException, match="no SRID") as error:
            insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 10), srid=0)
        assert "ST_SetSRID" in (error.value.diag.message_hint or "")

    def test_geometry_update_recomputes_area_and_timestamp(
        self, conn: psycopg.Connection[Any]
    ) -> None:
        parcel_id = insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 10))
        conn.execute("UPDATE parcels SET updated_at = '2000-01-01' WHERE id = %s", (parcel_id,))
        conn.execute(
            "UPDATE parcels SET geom = ST_GeomFromText(%s, 2154) WHERE id = %s",
            (square_wkt(X0, Y0, 20), parcel_id),
        )
        row = conn.execute(
            "SELECT area_m2, updated_at > '2000-01-02' FROM parcels WHERE id = %s", (parcel_id,)
        ).fetchone()
        assert row == (Decimal("400.00"), True)


@pytest.mark.usefixtures("schema")
class TestManagementUnits:
    def test_insert_creates_a_stale_unit(self, conn: psycopg.Connection[Any]) -> None:
        insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 10))
        assert unit_states(conn) == {"0000A": True}

    def test_refresh_merges_parcels_and_clears_the_flag(
        self, conn: psycopg.Connection[Any]
    ) -> None:
        insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 100))
        insert_parcel(conn, "770220000A0002", square_wkt(X0 + 100, Y0, 100))
        insert_parcel(conn, "770220000B0001", square_wkt(X0, Y0 + 500, 50), section_code="0000B")

        assert conn.execute("SELECT refresh_management_units()").fetchone() == (2,)

        rows = conn.execute(
            "SELECT section_code, is_stale, ST_NumGeometries(geom), ST_Area(geom), "
            "GeometryType(geom), refreshed_at IS NOT NULL "
            "FROM management_units ORDER BY section_code"
        ).fetchall()
        # The two adjacent squares of section A dissolve into one polygon.
        assert rows == [
            ("0000A", False, 1, 20000.0, "MULTIPOLYGON", True),
            ("0000B", False, 1, 2500.0, "MULTIPOLYGON", True),
        ]

    def test_only_stale_units_are_rebuilt(self, conn: psycopg.Connection[Any]) -> None:
        insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 100))
        insert_parcel(conn, "770220000B0001", square_wkt(X0, Y0 + 500, 50), section_code="0000B")
        conn.execute("SELECT refresh_management_units()")

        conn.execute("UPDATE parcels SET is_forest = true WHERE source_id = '770220000B0001'")

        assert unit_states(conn) == {"0000A": False, "0000B": True}
        assert conn.execute("SELECT refresh_management_units()").fetchone() == (1,)

    def test_moving_a_parcel_flags_both_sections(self, conn: psycopg.Connection[Any]) -> None:
        insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 100))
        insert_parcel(conn, "770220000B0001", square_wkt(X0, Y0 + 500, 50), section_code="0000B")
        conn.execute("SELECT refresh_management_units()")

        conn.execute(
            "UPDATE parcels SET section_code = '0000B' WHERE source_id = '770220000A0001'"
        )

        assert unit_states(conn) == {"0000A": True, "0000B": True}

    def test_unit_without_parcels_is_removed(self, conn: psycopg.Connection[Any]) -> None:
        insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 100))
        conn.execute("SELECT refresh_management_units()")

        conn.execute("DELETE FROM parcels")

        assert unit_states(conn) == {"0000A": True}
        assert conn.execute("SELECT refresh_management_units()").fetchone() == (0,)
        assert unit_states(conn) == {}


@pytest.mark.usefixtures("schema")
def test_forest_flag_follows_the_covered_share(conn: psycopg.Connection[Any]) -> None:
    insert_parcel(conn, "770220000A0001", square_wkt(X0, Y0, 100))
    insert_parcel(conn, "770220000A0002", square_wkt(X0 + 100, Y0, 100))
    # A forest polygon covering 60 % of the first parcel and 10 % of the
    # second, stored in WGS84 to exercise the reprojection.
    forest_wkt = (
        f"POLYGON(({X0 + 40} {Y0}, {X0 + 110} {Y0}, {X0 + 110} {Y0 + 100}, "
        f"{X0 + 40} {Y0 + 100}, {X0 + 40} {Y0}))"
    )
    conn.execute("CREATE TABLE forest (id int, shape geometry)")
    conn.execute(
        "INSERT INTO forest VALUES (1, ST_Transform(ST_GeomFromText(%s, 2154), 4326))",
        (forest_wkt,),
    )

    count = conn.execute("SELECT flag_forest_parcels('forest', 'shape', 0.5)").fetchone()

    assert count == (1,)
    rows = conn.execute("SELECT source_id, is_forest FROM parcels ORDER BY source_id").fetchall()
    assert rows == [("770220000A0001", True), ("770220000A0002", False)]


@pytest.mark.usefixtures("schema")
def test_forest_flag_rejects_an_out_of_range_share(conn: psycopg.Connection[Any]) -> None:
    conn.execute("CREATE TABLE forest (geom geometry)")
    with pytest.raises(psycopg.errors.RaiseException, match="min_share"):
        conn.execute("SELECT flag_forest_parcels('forest', 'geom', 1.5)")
