# SPDX-License-Identifier: GPL-2.0-or-later
"""Dock panel: run the drop detection, browse the results, see a time series.

Nothing slow runs on the interface thread. The drop detection runs the
``parcelvigor:vigor_drop`` Processing algorithm in a
:class:`QgsProcessingAlgRunnerTask`; the time series of the selected parcel is
read in a :class:`QgsTask`. Both report back through Qt signals, which Qt
delivers on the interface thread.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from qgis.core import (
    QgsApplication,
    QgsCoordinateTransform,
    QgsProcessingAlgRunnerTask,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsTask,
    QgsVectorLayer,
)
from qgis.PyQt import uic
from qgis.PyQt.QtCore import QDate, Qt
from qgis.PyQt.QtWidgets import QDockWidget, QHeaderView, QTableWidgetItem, QWidget

from ..connections import QgisConnectionError, connection_dsn, postgres_connection_names
from ..dependencies import REPORT_REQUIREMENTS, install_hint, missing_modules
from ..resources import STYLE_PATH
from .timeseries_chart import Point, TimeSeriesChart

FORM_CLASS, _ = uic.loadUiType(str(Path(__file__).resolve().parent / "dock_widget.ui"))

ALGORITHM_ID = "parcelvigor:vigor_drop"
# Attribute shown in each table column, and its number format (None for text).
TABLE_COLUMNS = (
    ("source_id", None),
    ("section_code", None),
    ("ndvi_previous", "{:.3f}"),
    ("ndvi_season", "{:.3f}"),
    ("ndvi_change_pct", "{:+.1f}"),
)
# Zoom margin around the selected parcel, as a share of its size.
ZOOM_MARGIN = 0.5


class NumericItem(QTableWidgetItem):
    """Table cell shown formatted but sorted by its numeric value."""

    def __init__(self, value: float, pattern: str) -> None:
        """Create the cell.

        Args:
            value: Number used for sorting.
            pattern: str.format pattern used for display.
        """
        super().__init__(pattern.format(value))
        self.value = value
        self.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))

    def __lt__(self, other: QTableWidgetItem) -> bool:
        """Compare numerically with another numeric cell."""
        if isinstance(other, NumericItem):
            return self.value < other.value
        return super().__lt__(other)


def default_year() -> int:
    """Most recent year whose April-September season is over."""
    today = QDate.currentDate()
    return today.year() if today.month() >= 10 else today.year() - 1


class ParcelVigorDockWidget(QDockWidget, FORM_CLASS):
    """The QParcelVigor panel."""

    def __init__(self, iface: Any, parent: QWidget | None = None) -> None:
        """Build the panel.

        Args:
            iface: The QgisInterface, for the map canvas.
            parent: Parent widget.
        """
        super().__init__(parent)
        self.setupUi(self)
        self.setObjectName("QParcelVigorDock")
        self.iface = iface
        self.chart = TimeSeriesChart(self.chartContainer)
        self.chartLayout.addWidget(self.chart)
        self._run_task: QgsProcessingAlgRunnerTask | None = None
        self._series_task: QgsTask | None = None
        self._context: QgsProcessingContext | None = None
        self._feedback: QgsProcessingFeedback | None = None
        self._layer_id: str | None = None
        self._dsn: str | None = None
        self._schema = ""
        self._prepare_widgets()
        self._connect_signals()
        self.refresh_connections()

    def _prepare_widgets(self) -> None:
        self.yearSpinBox.setValue(default_year())
        self.resultsTable.setColumnCount(len(TABLE_COLUMNS))
        self.resultsTable.setHorizontalHeaderLabels(
            [
                self.tr("Parcel"),
                self.tr("Section"),
                self.tr("NDVI N-1"),
                self.tr("NDVI N"),
                self.tr("Change %"),
            ]
        )
        header = self.resultsTable.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.resultsTable.verticalHeader().setVisible(False)
        self.messageLabel.setVisible(False)

    def _connect_signals(self) -> None:
        self.refreshButton.clicked.connect(self.refresh_connections)
        self.runButton.clicked.connect(self.run)
        self.cancelButton.clicked.connect(self.cancel)
        self.resultsTable.itemSelectionChanged.connect(self._on_selection_changed)

    # --- State -------------------------------------------------------------

    def refresh_connections(self) -> None:
        """Reload connections and enable what can be used."""
        current = self.connectionComboBox.currentText()
        self.connectionComboBox.clear()
        missing = missing_modules(REPORT_REQUIREMENTS)
        names = [] if missing else postgres_connection_names()
        self.connectionComboBox.addItems(names)
        if current in names:
            self.connectionComboBox.setCurrentText(current)

        if missing:
            self._show_message(install_hint(missing))
        elif not names:
            self._show_message(
                self.tr(
                    "No PostGIS connection is configured in QGIS. Create one in the Browser "
                    "panel (PostgreSQL, New Connection...), then press Refresh."
                )
            )
        else:
            self._show_message("")
        self._set_inputs_enabled(bool(names), running=False)
        self.refreshButton.setEnabled(not missing)

    def _show_message(self, text: str) -> None:
        self.messageLabel.setText(text)
        self.messageLabel.setVisible(bool(text))

    def _set_inputs_enabled(self, enabled: bool, running: bool) -> None:
        for widget in (
            self.connectionComboBox,
            self.schemaLineEdit,
            self.yearSpinBox,
            self.thresholdSpinBox,
            self.runButton,
        ):
            widget.setEnabled(enabled and not running)
        self.refreshButton.setEnabled(not running)
        self.cancelButton.setEnabled(running)

    def is_running(self) -> bool:
        """Whether a detection is in progress."""
        return self._run_task is not None

    def _log(self, text: str) -> None:
        self.logTextEdit.appendPlainText(f"{datetime.now():%H:%M:%S}  {text}")

    # --- Drop detection --------------------------------------------------

    def run(self) -> None:
        """Start the drop detection in a background task."""
        if self.is_running():
            return
        connection = self.connectionComboBox.currentText()
        schema = self.schemaLineEdit.text().strip() or "parcelvigor"
        try:
            self._dsn = connection_dsn(connection)
        except QgisConnectionError as exc:
            self._log(str(exc))
            return
        self._schema = schema
        algorithm = QgsApplication.processingRegistry().createAlgorithmById(ALGORITHM_ID)
        if algorithm is None:
            self._log(self.tr("The QParcelVigor Processing provider is not loaded."))
            return
        parameters = {
            "CONNECTION": connection,
            "SCHEMA": schema,
            "YEAR": self.yearSpinBox.value(),
            "THRESHOLD": self.thresholdSpinBox.value(),
            "OUTPUT": "TEMPORARY_OUTPUT",
        }
        self._context = QgsProcessingContext()
        self._context.setProject(QgsProject.instance())
        self._feedback = QgsProcessingFeedback()
        self._feedback.progressChanged.connect(self._on_progress)
        self._run_task = QgsProcessingAlgRunnerTask(
            algorithm, parameters, self._context, self._feedback
        )
        self._run_task.executed.connect(self._on_run_finished)
        self.progressBar.setValue(0)
        self._set_inputs_enabled(True, running=True)
        self._log(
            self.tr("Looking for drops above {threshold} % in {year}...").format(
                threshold=parameters["THRESHOLD"], year=parameters["YEAR"]
            )
        )
        QgsApplication.taskManager().addTask(self._run_task)

    def cancel(self) -> None:
        """Ask the running detection to stop."""
        if self._run_task is not None:
            self._run_task.cancel()
            self._log(self.tr("Cancelling..."))

    def _on_progress(self, value: float) -> None:
        self.progressBar.setValue(int(value))

    def _on_run_finished(self, successful: bool, results: dict[str, Any]) -> None:
        context = self._context
        self._run_task = None
        self._set_inputs_enabled(True, running=False)
        if not successful or context is None:
            self._log(self.tr("The detection failed or was cancelled. See the Processing log."))
            return
        layer = context.takeResultLayer(results.get("OUTPUT", ""))
        if layer is None:
            self._log(self.tr("The detection returned no layer."))
            return
        self._add_result_layer(layer)
        self.progressBar.setValue(100)
        self._log(self.tr("{count} parcels found.").format(count=layer.featureCount()))

    def _add_result_layer(self, layer: QgsVectorLayer) -> None:
        layer.setName(self.tr("Vigor drops {year}").format(year=self.yearSpinBox.value()))
        layer.loadNamedStyle(str(STYLE_PATH))
        QgsProject.instance().addMapLayer(layer)
        self._layer_id = layer.id()
        self.populate_table(layer)

    def populate_table(self, layer: QgsVectorLayer) -> None:
        """Fill the results table from a vigor drop layer.

        Args:
            layer: Output of the vigor_drop algorithm.
        """
        self.resultsTable.setSortingEnabled(False)
        self.resultsTable.setRowCount(0)
        for feature in layer.getFeatures():
            row = self.resultsTable.rowCount()
            self.resultsTable.insertRow(row)
            for column, (name, pattern) in enumerate(TABLE_COLUMNS):
                value = feature[name]
                item = (
                    NumericItem(float(value), pattern) if pattern else QTableWidgetItem(str(value))
                )
                item.setData(Qt.ItemDataRole.UserRole, feature.id())
                self.resultsTable.setItem(row, column, item)
        self.resultsTable.setSortingEnabled(True)
        self.resultsTable.sortItems(len(TABLE_COLUMNS) - 1, Qt.SortOrder.AscendingOrder)

    # --- Selection, zoom and time series ----------------------------------

    def _selected_feature(self) -> Any:
        layer = QgsProject.instance().mapLayer(self._layer_id) if self._layer_id else None
        items = self.resultsTable.selectedItems()
        if layer is None or not items:
            return None, None
        feature_id = items[0].data(Qt.ItemDataRole.UserRole)
        return layer, layer.getFeature(feature_id)

    def _on_selection_changed(self) -> None:
        layer, feature = self._selected_feature()
        if layer is None or feature is None or not feature.isValid():
            return
        layer.selectByIds([feature.id()])
        self._zoom_to(layer, feature)
        self.load_time_series(int(feature["parcel_id"]), str(feature["source_id"]))

    def _zoom_to(self, layer: QgsVectorLayer, feature: Any) -> None:
        canvas = self.iface.mapCanvas()
        transform = QgsCoordinateTransform(
            layer.crs(), canvas.mapSettings().destinationCrs(), QgsProject.instance()
        )
        extent = transform.transformBoundingBox(feature.geometry().boundingBox())
        extent.scale(1.0 + ZOOM_MARGIN)
        canvas.setExtent(extent)
        canvas.refresh()

    def load_time_series(self, parcel_id: int, label: str) -> None:
        """Read the observations of a parcel in the background and plot them.

        Args:
            parcel_id: Database id of the parcel.
            label: Text shown above the chart.
        """
        if self._dsn is None:
            return
        dsn, schema = self._dsn, self._schema
        self.chart.set_series([], empty_message=self.tr("Loading..."))

        def read(task: QgsTask) -> list[Point]:
            from parcelvigor import report
            from parcelvigor.config import Settings
            from parcelvigor.db import connect

            with connect(Settings(db_dsn=dsn, db_schema=schema)) as conn:
                series = report.parcel_time_series(conn, schema, parcel_id)
            return [Point(point.acquired_on, point.ndvi_median) for point in series]

        def finished(exception: Exception | None, points: list[Point] | None = None) -> None:
            self._series_task = None
            if exception is not None:
                self._log(self.tr("Cannot read the time series: {error}").format(error=exception))
                self.chart.set_series([], empty_message=self.tr("No data."))
                return
            self.chart.set_series(
                points or [],
                title=label,
                empty_message=self.tr("No observation for this parcel."),
            )

        self._series_task = QgsTask.fromFunction(
            self.tr("Reading NDVI time series"), read, on_finished=finished
        )
        QgsApplication.taskManager().addTask(self._series_task)

    def shutdown(self) -> None:
        """Cancel background work before the panel is destroyed."""
        for task in (self._run_task, self._series_task):
            if task is not None:
                task.cancel()
