# SPDX-License-Identifier: GPL-2.0-or-later
"""Fixtures for tests that run inside a QGIS Python environment.

Outside QGIS (plain virtualenv) the whole folder is ignored, so ``pytest`` at
the repository root still works. CI runs this folder in a QGIS container.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

PLUGIN_PARENT = Path(__file__).resolve().parents[2] / "plugin"

if importlib.util.find_spec("qgis") is None:
    collect_ignore_glob = ["test_*.py"]
else:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if str(PLUGIN_PARENT) not in sys.path:
        sys.path.insert(0, str(PLUGIN_PARENT))

TEST_CONNECTION = "qparcelvigor-test"


@pytest.fixture(scope="session")
def qgis_app() -> Any:
    from qgis.testing import start_app

    return start_app()


@pytest.fixture
def iface(qgis_app: Any) -> Any:
    from qgis.testing.mocked import get_iface

    return get_iface()


@pytest.fixture
def provider(qgis_app: Any) -> Iterator[Any]:
    """The QParcelVigor provider, registered for one test."""
    from qgis.core import QgsApplication

    from qparcelvigor.processing_provider import ParcelVigorProvider

    registry = QgsApplication.processingRegistry()
    instance = registry.providerById("parcelvigor")
    created = instance is None
    if created:
        instance = ParcelVigorProvider()
        registry.addProvider(instance)
    yield instance
    if created:
        registry.removeProvider(instance)


@pytest.fixture
def qgis_connection(qgis_app: Any, test_dsn: str) -> Iterator[str]:
    """A PostgreSQL connection saved in the QGIS settings, pointing at PV_TEST_DSN."""
    from psycopg.conninfo import conninfo_to_dict
    from qgis.core import QgsDataSourceUri, QgsProviderRegistry

    parts = conninfo_to_dict(test_dsn)
    uri = QgsDataSourceUri()
    uri.setConnection(
        str(parts.get("host", "localhost")),
        str(parts.get("port", "5432")),
        str(parts.get("dbname", "")),
        str(parts.get("user", "")),
        str(parts.get("password", "")),
    )
    metadata = QgsProviderRegistry.instance().providerMetadata("postgres")
    # Same as ticking "Store" next to the user name and password in the dialog.
    configuration = {"saveUsername": True, "savePassword": True}
    metadata.saveConnection(
        metadata.createConnection(uri.uri(False), configuration), TEST_CONNECTION
    )
    yield TEST_CONNECTION
    metadata.deleteConnection(TEST_CONNECTION)
