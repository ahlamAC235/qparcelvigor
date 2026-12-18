# SPDX-License-Identifier: GPL-2.0-or-later
"""Loading and unloading the plugin as QGIS does."""

from __future__ import annotations

import configparser
import re
from typing import Any

from tests.conftest import REPOSITORY_ROOT
from tests.plugin.conftest import PLUGIN_PARENT


def test_plugin_loads_and_unloads_cleanly(iface: Any) -> None:
    from qgis.core import QgsApplication

    import qparcelvigor

    registry = QgsApplication.processingRegistry()
    assert registry.providerById("parcelvigor") is None

    plugin = qparcelvigor.classFactory(iface)
    plugin.initGui()
    assert registry.providerById("parcelvigor") is not None
    assert plugin.action is not None and plugin.action.isCheckable()

    plugin.action.setChecked(True)
    assert plugin.dock is not None

    plugin.unload()
    assert registry.providerById("parcelvigor") is None
    assert (plugin.action, plugin.dock, plugin.provider) == (None, None, None)


def test_init_processing_alone_registers_the_provider(iface: Any) -> None:
    from qgis.core import QgsApplication

    import qparcelvigor

    plugin = qparcelvigor.classFactory(iface)
    plugin.initProcessing()
    plugin.initProcessing()  # called twice by some QGIS versions
    assert QgsApplication.processingRegistry().providerById("parcelvigor") is plugin.provider
    plugin.unload()


def test_metadata_is_complete_and_matches_the_package_version() -> None:
    metadata = configparser.ConfigParser()
    metadata.read(PLUGIN_PARENT / "qparcelvigor" / "metadata.txt", encoding="utf-8")
    general = metadata["general"]
    required = [
        "name",
        "description",
        "about",
        "version",
        "author",
        "email",
        "repository",
        "tracker",
        "homepage",
        "tags",
        "license",
        "changelog",
        "qgisMinimumVersion",
        "hasProcessingProvider",
    ]
    assert all(general.get(key) for key in required)
    assert general["qgisMinimumVersion"] == "3.34"
    assert general["hasProcessingProvider"] == "yes"
    # A regex rather than tomllib, which QGIS 3.34's Python 3.10 lacks.
    pyproject = (REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "([^"]+)"', pyproject, re.MULTILINE)
    assert version is not None
    assert general["version"] == version.group(1)
    assert (PLUGIN_PARENT / "qparcelvigor" / general["icon"]).is_file()
