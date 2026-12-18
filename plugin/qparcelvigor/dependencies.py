# SPDX-License-Identifier: GPL-2.0-or-later
"""Finding the parcelvigor package and the third-party libraries it needs.

The plugin ZIP carries a copy of the pure-Python ``parcelvigor`` package in
``vendor/``. An installed copy (``pip install parcelvigor`` or an editable
install for development) takes precedence over it, so a developer always runs
the code they are editing.

Compiled libraries (psycopg, rasterio) cannot be vendored in a
platform-independent ZIP. They must be installed in the Python environment of
QGIS; :func:`missing_modules` lets each feature check what it needs and
explain how to install it.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

VENDOR_DIRECTORY = Path(__file__).resolve().parent / "vendor"

# Import name -> name to give to pip.
REPORT_REQUIREMENTS = {"psycopg": "psycopg[binary]"}
PIPELINE_REQUIREMENTS = {
    "psycopg": "psycopg[binary]",
    "numpy": "numpy",
    "rasterio": "rasterio",
    "pystac_client": "pystac-client",
}


def ensure_pipeline_importable() -> None:
    """Make ``import parcelvigor`` work, preferring an installed copy."""
    if importlib.util.find_spec("parcelvigor") is not None:
        return
    vendor = str(VENDOR_DIRECTORY)
    if VENDOR_DIRECTORY.is_dir() and vendor not in sys.path:
        # Appended, not prepended: the vendored copy must never shadow a
        # package of the same name that QGIS or the user installed.
        sys.path.append(vendor)


def missing_modules(requirements: dict[str, str]) -> list[str]:
    """Pip names of the required modules that cannot be imported.

    Args:
        requirements: Import names mapped to pip names.

    Returns:
        The pip names of the missing modules, in the given order.
    """
    return [
        pip_name
        for module, pip_name in requirements.items()
        if importlib.util.find_spec(module) is None
    ]


def install_hint(missing: list[str]) -> str:
    """Explain how to install missing packages in the QGIS Python environment.

    Args:
        missing: Pip names, as returned by :func:`missing_modules`.

    Returns:
        A short English message with the command to run.
    """
    packages = " ".join(f'"{name}"' if "[" in name else name for name in missing)
    return (
        f"Missing Python packages: {', '.join(missing)}. Install them in the Python "
        f"environment of QGIS, for example from the OSGeo4W Shell on Windows or a "
        f"terminal elsewhere: python -m pip install --user {packages}  "
        "then restart QGIS."
    )
