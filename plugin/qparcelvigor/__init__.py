# SPDX-License-Identifier: GPL-2.0-or-later
"""QParcelVigor QGIS plugin.

QGIS imports this package and calls :func:`classFactory` to create the plugin
instance. Nothing heavy is imported here, so a missing optional dependency
cannot prevent QGIS from starting.
"""

from __future__ import annotations

from typing import Any


def classFactory(iface: Any) -> Any:
    """Create the plugin instance.

    Args:
        iface: The QgisInterface of the running QGIS.

    Returns:
        The plugin object.
    """
    from .dependencies import ensure_pipeline_importable

    ensure_pipeline_importable()
    from .plugin import QParcelVigorPlugin

    return QParcelVigorPlugin(iface)
