# SPDX-License-Identifier: GPL-2.0-or-later
"""Schema installation: idempotence, catalogue registration, rollback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import psycopg
import pytest

from parcelvigor.db import apply_sql_files, default_sql_directory
from parcelvigor.errors import DatabaseError
from tests.integration.helpers import insert_parcel, square_wkt

EXPECTED_TABLES = {"parcels", "management_units", "scenes", "ndvi_observations"}
EXPECTED_VIEWS = {"v_season_ndvi", "v_vigor_change", "v_vigor_drop"}
EXPECTED_FUNCTIONS = {
    "refresh_management_units",
    "season_ndvi",
    "flag_forest_parcels",
    "parcels_prepare_geometry",
    "mark_management_unit_stale",
    "parcels_flag_management_unit",
    "vigor_drop",
}


def catalogue_snapshot(conn: psycopg.Connection[Any], schema: str) -> dict[str, list[Any]]:
    """Everything init-db creates, in a comparable form."""
    queries = {
        "relations": "SELECT relname, relkind FROM pg_class "
        "WHERE relnamespace = %s::regnamespace ORDER BY relname",
        "columns": "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = %s ORDER BY table_name, ordinal_position",
        "functions": "SELECT proname, pg_get_function_identity_arguments(oid) FROM pg_proc "
        "WHERE pronamespace = %s::regnamespace ORDER BY 1, 2",
        "triggers": "SELECT tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
        "WHERE c.relnamespace = %s::regnamespace AND NOT tgisinternal ORDER BY 1",
        "constraints": "SELECT conname FROM pg_constraint "
        "WHERE connamespace = %s::regnamespace ORDER BY 1",
    }
    return {name: conn.execute(query, (schema,)).fetchall() for name, query in queries.items()}


def test_expected_objects_exist(conn: psycopg.Connection[Any], schema: str) -> None:
    snapshot = catalogue_snapshot(conn, schema)
    relations = {name: kind for name, kind in snapshot["relations"]}
    assert {name for name, kind in relations.items() if kind == "r"} == EXPECTED_TABLES
    assert {name for name, kind in relations.items() if kind == "v"} == EXPECTED_VIEWS
    assert {name for name, _ in snapshot["functions"]} == EXPECTED_FUNCTIONS
    assert [name for (name,) in snapshot["triggers"]] == [
        "parcels_flag_management_unit",
        "parcels_prepare_geometry",
    ]


def test_second_run_changes_nothing_and_keeps_data(
    conn: psycopg.Connection[Any], schema: str
) -> None:
    insert_parcel(conn, "770220000A0001", square_wkt(660000, 6810000, 10))
    conn.commit()
    before = catalogue_snapshot(conn, schema)

    apply_sql_files(conn, default_sql_directory(), schema)

    assert catalogue_snapshot(conn, schema) == before
    assert conn.execute("SELECT count(*) FROM parcels").fetchone() == (1,)


def test_geometry_columns_report_lambert93_multipolygons(
    conn: psycopg.Connection[Any], schema: str
) -> None:
    rows = conn.execute(
        "SELECT f_table_name, type, srid FROM geometry_columns "
        "WHERE f_table_schema = %s ORDER BY f_table_name",
        (schema,),
    ).fetchall()
    assert rows == [
        ("management_units", "MULTIPOLYGON", 2154),
        ("parcels", "MULTIPOLYGON", 2154),
        ("v_vigor_change", "MULTIPOLYGON", 2154),
        ("v_vigor_drop", "MULTIPOLYGON", 2154),
    ]


def test_every_function_is_documented_and_pins_its_search_path(
    conn: psycopg.Connection[Any], schema: str
) -> None:
    rows = conn.execute(
        "SELECT proname, obj_description(oid, 'pg_proc'), proconfig FROM pg_proc "
        "WHERE pronamespace = %s::regnamespace",
        (schema,),
    ).fetchall()
    for name, comment, config in rows:
        assert comment, f"{name} has no COMMENT ON FUNCTION"
        assert config == [f"search_path={schema}, public"], name


def test_postgis_is_not_installed_in_the_project_schema(
    conn: psycopg.Connection[Any], schema: str
) -> None:
    row = conn.execute(
        "SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname = 'postgis'"
    ).fetchone()
    assert row == ("public",)


def test_failing_script_rolls_everything_back(
    conn: psycopg.Connection[Any], tmp_path: Path
) -> None:
    (tmp_path / "001_ok.sql").write_text("CREATE TABLE created_then_rolled_back (id int);")
    (tmp_path / "002_broken.sql").write_text("CREATE TABLE oops (;")

    with pytest.raises(DatabaseError, match=r"002_broken\.sql"):
        apply_sql_files(conn, tmp_path, "pvtest_rollback")

    row = conn.execute(
        "SELECT count(*) FROM pg_namespace WHERE nspname = 'pvtest_rollback'"
    ).fetchone()
    assert row == (0,)
