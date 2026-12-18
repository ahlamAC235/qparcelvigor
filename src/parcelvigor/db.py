# SPDX-License-Identifier: GPL-2.0-or-later
"""Database connection, schema installation and batch helpers.

Every SQL statement built in Python goes through :mod:`psycopg.sql`: table and
schema names are composed with :class:`psycopg.sql.Identifier` and values are
always passed as query parameters, never formatted into the text.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from typing import Any, TypeVar

import psycopg
from psycopg import sql

from parcelvigor.config import Settings
from parcelvigor.errors import DatabaseError

logger = logging.getLogger(__name__)

# Arbitrary but fixed key for pg_advisory_xact_lock: two init-db runs at the
# same time would otherwise race on CREATE OR REPLACE FUNCTION and fail with
# "tuple concurrently updated".
_SCHEMA_LOCK_KEY = 7_202_201

_SQL_FILE_GLOB = "[0-9][0-9][0-9]_*.sql"

_Item = TypeVar("_Item")


@contextmanager
def connect(settings: Settings) -> Iterator[psycopg.Connection[Any]]:
    """Open a connection described by the settings and close it afterwards.

    The connection is not in autocommit mode: callers group their work in
    ``with conn.transaction():`` blocks or call ``commit()`` themselves.

    Args:
        settings: Settings providing ``db_dsn``.

    Yields:
        An open psycopg connection.

    Raises:
        ConfigurationError: No connection string is configured.
        DatabaseError: The server cannot be reached or refused the login.
    """
    dsn = settings.require_dsn()
    try:
        conn = psycopg.connect(dsn, application_name="parcelvigor")
    except psycopg.OperationalError as exc:
        raise DatabaseError(
            f"Cannot connect to PostgreSQL: {exc}".strip()
            + "\nCheck PV_DB_DSN and that the database is running "
            "(docker compose --env-file .env -f docker/docker-compose.yml up -d)."
        ) from exc
    try:
        yield conn
    finally:
        conn.close()


def table(schema: str, name: str) -> sql.Identifier:
    """Schema-qualified identifier of a table, view or function.

    Args:
        schema: Schema name.
        name: Object name.

    Returns:
        An identifier that renders as ``"schema"."name"``.
    """
    return sql.Identifier(schema, name)


def default_sql_directory() -> Path:
    """Locate the SQL scripts shipped with the package.

    An installed wheel or the plugin's vendored copy has them in
    ``parcelvigor/sql``. A source checkout has them in ``sql/`` at the
    repository root.

    Returns:
        The directory holding ``001_schema.sql`` and the following files.

    Raises:
        DatabaseError: Neither location holds the scripts.
    """
    package_dir = Path(__file__).resolve().parent
    for candidate in (package_dir / "sql", package_dir.parents[1] / "sql"):
        if any(candidate.glob(_SQL_FILE_GLOB)):
            return candidate
    raise DatabaseError(
        f"SQL scripts not found next to {package_dir} or at the repository root; "
        "pass --sql-dir explicitly."
    )


def apply_sql_files(conn: psycopg.Connection[Any], directory: Path, schema: str) -> list[Path]:
    """Create or update the schema by running the numbered SQL scripts.

    The scripts run in name order inside a single transaction, after the
    schema has been created and put first on the search_path. They are
    written to be idempotent, so running this again upgrades functions and
    views in place and leaves data untouched.

    Args:
        conn: Open connection.
        directory: Directory holding ``NNN_name.sql`` files.
        schema: Target schema, created if missing.

    Returns:
        The files that were applied, in order.

    Raises:
        DatabaseError: No script was found or one of them failed. The whole
            transaction is rolled back in that case.
    """
    files = sorted(directory.glob(_SQL_FILE_GLOB))
    if not files:
        raise DatabaseError(f"No NNN_*.sql file found in {directory}.")

    try:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK_KEY,))
            conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
            # SET LOCAL ends with the transaction. Functions created meanwhile
            # capture this value through SET search_path FROM CURRENT.
            conn.execute(
                sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema))
            )
            for path in files:
                logger.info("Applying %s to schema %s", path.name, schema)
                _execute_script(conn, path)
    except psycopg.Error as exc:
        raise DatabaseError(f"Schema installation failed: {exc}") from exc
    return files


def _execute_script(conn: psycopg.Connection[Any], path: Path) -> None:
    # Sent as bytes with no parameters: psycopg then uses the simple query
    # protocol, which accepts several statements, and leaves the % signs of
    # format() calls in the scripts alone.
    script = path.read_bytes()
    try:
        conn.execute(script)
    except psycopg.Error as exc:
        raise DatabaseError(f"{path.name}: {exc}") from exc


def chunked(items: Iterable[_Item], size: int) -> Iterator[list[_Item]]:
    """Split an iterable into lists of at most ``size`` items.

    Args:
        items: Items to split. Consumed lazily.
        size: Maximum length of each chunk, at least 1.

    Yields:
        Consecutive chunks; the last one may be shorter.

    Raises:
        ValueError: ``size`` is lower than 1.
    """
    if size < 1:
        raise ValueError(f"chunk size must be at least 1, got {size}")
    iterator = iter(items)
    while chunk := list(islice(iterator, size)):
        yield chunk


def execute_batches(
    conn: psycopg.Connection[Any],
    query: sql.Composable,
    rows: Iterable[Sequence[Any]],
    batch_size: int,
) -> int:
    """Run ``executemany`` over the rows, one round trip per batch.

    Args:
        conn: Open connection. The caller owns the transaction.
        query: Parametrised statement.
        rows: Parameter tuples, one per execution.
        batch_size: Rows per round trip.

    Returns:
        The number of rows sent.
    """
    sent = 0
    with conn.cursor() as cursor:
        for batch in chunked(rows, batch_size):
            cursor.executemany(query, batch)
            sent += len(batch)
    return sent
