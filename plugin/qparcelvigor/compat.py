# SPDX-License-Identifier: GPL-2.0-or-later
"""The few places where QGIS 3.34 (Qt 5) and QGIS 4 (Qt 6) differ.

Everything else is written once with fully scoped enum names, which both Qt
bindings accept.
"""

from __future__ import annotations

from typing import Any

from qgis.core import Qgis, QgsField
from qgis.PyQt.QtCore import QMetaType, QVariant

# QgsField accepts QMetaType.Type from QGIS 3.38 on; QGIS 4 drops QVariant.Type.
_FIELD_TYPES_USE_METATYPE = Qgis.versionInt() >= 33800


def field(name: str, kind: str) -> QgsField:
    """Create a field from a portable type name.

    Args:
        name: Field name.
        kind: One of ``"int"``, ``"long"``, ``"double"`` or ``"string"``.

    Returns:
        The field.
    """
    if _FIELD_TYPES_USE_METATYPE:
        types: dict[str, Any] = {
            "int": QMetaType.Type.Int,
            "long": QMetaType.Type.LongLong,
            "double": QMetaType.Type.Double,
            "string": QMetaType.Type.QString,
        }
    else:
        types = {
            "int": QVariant.Int,
            "long": QVariant.LongLong,
            "double": QVariant.Double,
            "string": QVariant.String,
        }
    return QgsField(name, types[kind])


def mouse_position(event: Any) -> Any:
    """Local position of a mouse event as a QPoint (Qt 6 and Qt 5).

    Args:
        event: QMouseEvent or QHelpEvent.

    Returns:
        The position in widget coordinates.
    """
    if hasattr(event, "position"):
        return event.position().toPoint()
    return event.pos()


def global_mouse_position(event: Any) -> Any:
    """Screen position of a mouse event as a QPoint (Qt 6 and Qt 5).

    Args:
        event: QMouseEvent.

    Returns:
        The position in screen coordinates.
    """
    if hasattr(event, "globalPosition"):
        return event.globalPosition().toPoint()
    return event.globalPos()
