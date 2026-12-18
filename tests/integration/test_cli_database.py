# SPDX-License-Identifier: GPL-2.0-or-later
"""The CLI commands that talk to the database, end to end."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql

from parcelvigor.cli import EXIT_OK, EXIT_RUNTIME_ERROR, main


@pytest.fixture
def cli_schema(
    conn: psycopg.Connection[Any], test_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[str]:
    """A schema name that only the CLI creates, dropped afterwards."""
    name = f"pvcli_{uuid.uuid4().hex[:12]}"
    monkeypatch.setenv("PV_DB_DSN", test_dsn)
    monkeypatch.setenv("PV_DB_SCHEMA", name)
    yield name
    conn.rollback()
    conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))
    conn.commit()


def count(conn: psycopg.Connection[Any], schema: str, table: str) -> int:
    query = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(schema, table))
    row = conn.execute(query).fetchone()
    conn.commit()
    assert row is not None
    return int(row[0])


def test_init_load_and_refresh(
    conn: psycopg.Connection[Any],
    cli_schema: str,
    test_data: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fixture = str(test_data / "parcels_77022_sample.geojson")

    assert main(["init-db"]) == EXIT_OK
    assert main(["init-db"]) == EXIT_OK
    assert main(["load-parcels", fixture, "--commune", "77022"]) == EXIT_OK
    assert "7 inserted, 0 updated, 4 rejected" in caplog.text
    assert "Rejected: 770220000A0006: geometry is LineString" in caplog.text
    assert main(["refresh-units"]) == EXIT_OK
    assert "Rebuilt 2 management units" in caplog.text

    assert count(conn, cli_schema, "parcels") == 7
    assert count(conn, cli_schema, "management_units") == 2


def test_schema_option_overrides_the_environment(
    conn: psycopg.Connection[Any], cli_schema: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PV_DB_SCHEMA", "ignored_schema")
    assert main(["--schema", cli_schema, "init-db"]) == EXIT_OK
    assert count(conn, cli_schema, "parcels") == 0


def test_loading_before_init_is_a_runtime_error(
    cli_schema: str, test_data: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fixture = str(test_data / "parcels_77022_sample.geojson")
    assert main(["load-parcels", fixture, "--commune", "77022"]) == EXIT_RUNTIME_ERROR
    assert "Has init-db been run" in caplog.text


def test_flag_forest_from_the_command_line(
    conn: psycopg.Connection[Any], cli_schema: str, test_data: Path
) -> None:
    fixture = str(test_data / "parcels_77022_sample.geojson")
    main(["init-db"])
    main(["load-parcels", fixture, "--commune", "77022"])
    # A forest layer covering every parcel of the fixture.
    conn.execute(
        sql.SQL(
            "CREATE TABLE {} AS "
            "SELECT ST_SetSRID(ST_Buffer(ST_Extent(geom)::geometry, 10), 2154) AS geom FROM {}"
        ).format(sql.Identifier(cli_schema, "forest"), sql.Identifier(cli_schema, "parcels"))
    )
    conn.commit()

    assert main(["flag-forest", "--table", f"{cli_schema}.forest"]) == EXIT_OK

    row = conn.execute(
        sql.SQL("SELECT bool_and(is_forest) FROM {}").format(sql.Identifier(cli_schema, "parcels"))
    ).fetchone()
    assert row == (True,)


def test_unknown_forest_table_is_a_runtime_error(
    cli_schema: str, caplog: pytest.LogCaptureFixture
) -> None:
    main(["init-db"])
    assert main(["flag-forest", "--table", "no_such_forest"]) == EXIT_RUNTIME_ERROR
    assert 'relation "no_such_forest" does not exist' in caplog.text
