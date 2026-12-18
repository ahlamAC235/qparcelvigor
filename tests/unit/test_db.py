# SPDX-License-Identifier: GPL-2.0-or-later
"""Database helpers that can be checked without a server."""

from __future__ import annotations

from pathlib import Path

import pytest

from parcelvigor.config import Settings
from parcelvigor.db import apply_sql_files, chunked, connect, default_sql_directory, table
from parcelvigor.errors import ConfigurationError, DatabaseError


def test_chunked_splits_and_keeps_the_remainder() -> None:
    assert list(chunked(range(7), 3)) == [[0, 1, 2], [3, 4, 5], [6]]


def test_chunked_of_nothing_yields_nothing() -> None:
    assert list(chunked([], 3)) == []


def test_chunked_rejects_a_zero_size() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        list(chunked([1], 0))


def test_table_identifier_is_schema_qualified_and_quoted() -> None:
    assert table("my schema", "parcels").as_string() == '"my schema"."parcels"'


def test_default_sql_directory_finds_the_numbered_scripts() -> None:
    names = sorted(path.name for path in default_sql_directory().glob("*.sql"))
    assert names == ["001_schema.sql", "002_functions.sql", "003_triggers.sql", "004_views.sql"]


def test_apply_sql_files_refuses_an_empty_directory(tmp_path: Path) -> None:
    # The check happens before the connection is used.
    with pytest.raises(DatabaseError, match="No NNN_"):
        apply_sql_files(None, tmp_path, "parcelvigor")  # type: ignore[arg-type]


def test_connect_without_dsn_explains_what_to_set() -> None:
    with pytest.raises(ConfigurationError, match="PV_DB_DSN"), connect(Settings()):
        pass


def test_connect_to_unreachable_server_raises_database_error() -> None:
    # Port 1 on localhost is never a PostgreSQL server; the refusal is
    # immediate and needs no network beyond the loopback interface.
    settings = Settings(db_dsn="postgresql://nobody@127.0.0.1:1/none?connect_timeout=2")
    with pytest.raises(DatabaseError, match="Cannot connect"), connect(settings):
        pass
