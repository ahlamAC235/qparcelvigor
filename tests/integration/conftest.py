# SPDX-License-Identifier: GPL-2.0-or-later
"""Fixtures for tests that need the PostGIS service.

Each test gets a brand new schema with a random name, built from the real SQL
scripts and dropped afterwards. Tests therefore never see each other's rows
and can run in any order, and the schema name is exercised as a parameter
rather than assumed to be ``parcelvigor``.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg import sql

from parcelvigor.db import apply_sql_files, default_sql_directory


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
