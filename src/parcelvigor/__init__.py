# SPDX-License-Identifier: GPL-2.0-or-later
"""Per-parcel Sentinel-2 NDVI statistics stored in PostGIS.

The package is deliberately free of any QGIS import: it can be driven from the
command line, from tests or from the QGIS plugin, which adds the user
interface on top of it.
"""

from parcelvigor.errors import ParcelVigorError

__all__ = ["ParcelVigorError", "__version__"]

__version__ = "0.1.0"
