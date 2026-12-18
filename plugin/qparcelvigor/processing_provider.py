# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing provider exposing the QParcelVigor algorithms."""

from __future__ import annotations

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .algorithms.base import tr
from .algorithms.compute_ndvi import ComputeNdviAlgorithm
from .algorithms.vigor_drop import VigorDropAlgorithm
from .resources import ICON_PATH


class ParcelVigorProvider(QgsProcessingProvider):
    """Provider ``parcelvigor`` with two algorithms."""

    def id(self) -> str:
        """Identifier used as the algorithm id prefix."""
        return "parcelvigor"

    def name(self) -> str:
        """Name shown in the toolbox."""
        return "QParcelVigor"

    def longName(self) -> str:
        """Name shown in tooltips."""
        return tr("QParcelVigor - parcel vegetation vigor")

    def icon(self) -> QIcon:
        """Icon shown in the toolbox."""
        return QIcon(str(ICON_PATH))

    def loadAlgorithms(self) -> None:
        """Register the algorithms."""
        self.addAlgorithm(ComputeNdviAlgorithm())
        self.addAlgorithm(VigorDropAlgorithm())
