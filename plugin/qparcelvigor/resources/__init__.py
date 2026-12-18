# SPDX-License-Identifier: GPL-2.0-or-later
"""Paths of the files bundled with the plugin."""

from pathlib import Path

RESOURCES_DIRECTORY = Path(__file__).resolve().parent
ICON_PATH = RESOURCES_DIRECTORY / "icons" / "qparcelvigor.svg"
STYLE_PATH = RESOURCES_DIRECTORY / "styles" / "ndvi_vigor.qml"
