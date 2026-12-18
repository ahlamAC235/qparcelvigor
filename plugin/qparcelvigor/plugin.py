# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin object: registers the Processing provider and the dock panel."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.core import QgsApplication, QgsSettings
from qgis.PyQt.QtCore import QCoreApplication, Qt, QTranslator
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .algorithms.base import tr
from .processing_provider import ParcelVigorProvider
from .resources import ICON_PATH

I18N_DIRECTORY = Path(__file__).resolve().parent / "i18n"
MENU = "&QParcelVigor"


class QParcelVigorPlugin:
    """Entry point created by :func:`qparcelvigor.classFactory`."""

    def __init__(self, iface: Any) -> None:
        """Keep the QGIS interface; nothing is built before initGui.

        Args:
            iface: The QgisInterface of the running QGIS.
        """
        self.iface = iface
        self.provider: ParcelVigorProvider | None = None
        self.action: QAction | None = None
        self.dock: Any = None
        self.translator: QTranslator | None = None

    def initProcessing(self) -> None:
        """Register the Processing provider (also called by qgis_process)."""
        if self.provider is None:
            self.provider = ParcelVigorProvider()
            QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self) -> None:
        """Install the translation, the provider, the menu entry and toolbar button."""
        self._install_translator()
        self.initProcessing()
        self.action = QAction(
            QIcon(str(ICON_PATH)), tr("Parcel vigor panel"), self.iface.mainWindow()
        )
        self.action.setCheckable(True)
        self.action.setToolTip(tr("Show the parcels with the largest NDVI drops"))
        self.action.toggled.connect(self._toggle_dock)
        self.iface.addPluginToMenu(MENU, self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self) -> None:
        """Remove everything initGui added."""
        if self.action is not None:
            self.iface.removePluginMenu(MENU, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action.deleteLater()
            self.action = None
        if self.dock is not None:
            self.dock.shutdown()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
        if self.translator is not None:
            QCoreApplication.removeTranslator(self.translator)
            self.translator = None

    def _install_translator(self) -> None:
        locale = str(QgsSettings().value("locale/userLocale", "en") or "en")[:2]
        path = I18N_DIRECTORY / f"qparcelvigor_{locale}.qm"
        if not path.is_file():
            return
        translator = QTranslator()
        if translator.load(str(path)):
            QCoreApplication.installTranslator(translator)
            self.translator = translator

    def _toggle_dock(self, visible: bool) -> None:
        if self.dock is None:
            # Imported on first use: the dock needs psycopg, the rest does not.
            from .gui.dock_widget import ParcelVigorDockWidget

            self.dock = ParcelVigorDockWidget(self.iface)
            self.dock.visibilityChanged.connect(self._sync_action)
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.dock.setVisible(visible)

    def _sync_action(self, visible: bool) -> None:
        if self.action is not None and self.action.isChecked() != visible:
            self.action.setChecked(visible)
