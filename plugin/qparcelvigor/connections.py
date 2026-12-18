# SPDX-License-Identifier: GPL-2.0-or-later
"""Reuse of the PostGIS connections the user already configured in QGIS."""

from __future__ import annotations

from qgis.core import QgsDataSourceUri, QgsProviderRegistry
from qgis.PyQt.QtCore import QCoreApplication

POSTGRES_PROVIDER = "postgres"


class QgisConnectionError(RuntimeError):
    """A named QGIS connection is missing or unusable."""


def postgres_connection_names() -> list[str]:
    """Names of the PostgreSQL connections saved in QGIS, sorted.

    Returns:
        The names, or an empty list when the provider is unavailable.
    """
    metadata = QgsProviderRegistry.instance().providerMetadata(POSTGRES_PROVIDER)
    if metadata is None:
        return []
    return sorted(metadata.connections().keys(), key=str.casefold)


def connection_dsn(name: str) -> str:
    """Libpq connection string of a saved QGIS connection.

    Credentials stored in the QGIS authentication database are expanded, so
    nothing has to be typed twice. The string is only ever handed to psycopg.

    Args:
        name: Connection name, as shown in the QGIS Browser.

    Returns:
        A ``key=value`` connection string.

    Raises:
        QgisConnectionError: No connection has this name, or it holds no
            credentials at all (no user name, authentication configuration
            or service).
    """
    metadata = QgsProviderRegistry.instance().providerMetadata(POSTGRES_PROVIDER)
    connection = metadata.connections().get(name) if metadata else None
    if connection is None:
        raise QgisConnectionError(f"No PostgreSQL connection named {name!r} in QGIS.")
    uri = QgsDataSourceUri(connection.uri())
    # QGIS asks for missing credentials itself and keeps them for its own use;
    # a plugin never sees them. Say so instead of letting libpq fail later.
    if not (uri.username() or uri.authConfigId() or uri.service()):
        raise QgisConnectionError(
            QCoreApplication.translate(
                "QParcelVigor",
                "The QGIS connection {name} has no stored user name or password. In the "
                "Browser panel, right-click it, choose Edit Connection, enter them and tick "
                "Store, or select an authentication configuration.",
            ).format(name=name)
        )
    return uri.connectionInfo(True)
