# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared test configuration.

A local ``.env`` file at the repository root is read for ``PV_TEST_DSN`` so
that ``pytest`` works right after ``docker compose up`` without exporting
anything. A variable already present in the environment always wins.

Tests that need the database ask for the ``schema`` fixture: each one gets a
brand new schema with a random name, built from the real SQL scripts and
dropped afterwards. Tests therefore never see each other's rows and can run
in any order, and the schema name is exercised as a parameter rather than
assumed to be ``parcelvigor``.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql

from parcelvigor.config import read_env_file
from parcelvigor.db import apply_sql_files, default_sql_directory

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
TEST_DATA = Path(__file__).resolve().parent / "data"


def _load_test_dsn() -> None:
    env_file = REPOSITORY_ROOT / ".env"
    if "PV_TEST_DSN" not in os.environ and env_file.is_file():
        value = read_env_file(env_file).get("PV_TEST_DSN")
        if value:
            os.environ["PV_TEST_DSN"] = value


_load_test_dsn()


@pytest.fixture
def test_data() -> Path:
    """Directory holding the small fixture files."""
    return TEST_DATA


@pytest.fixture(scope="session")
def test_dsn() -> str:
    dsn = os.environ.get("PV_TEST_DSN")
    if not dsn:
        pytest.skip("PV_TEST_DSN is not set; start docker/docker-compose.yml to run these tests")
    return dsn


@pytest.fixture
def conn(test_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    connection = psycopg.connect(test_dsn)
    yield connection
    connection.close()


@pytest.fixture
def schema(conn: psycopg.Connection[Any]) -> Iterator[str]:
    name = f"pvtest_{uuid.uuid4().hex[:12]}"
    apply_sql_files(conn, default_sql_directory(), name)
    # Unqualified names in the tests resolve to the fresh schema.
    conn.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(name)))
    conn.commit()
    yield name
    conn.rollback()
    conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))
    conn.commit()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Tag tests with the marker named after their directory."""
    for item in items:
        parts = Path(str(item.fspath)).parts
        if "integration" in parts:
            item.add_marker(pytest.mark.integration)
        elif "plugin" in parts:
            item.add_marker(pytest.mark.plugin)
