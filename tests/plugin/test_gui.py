# SPDX-License-Identifier: GPL-2.0-or-later
"""Dock panel and time series chart."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest


@pytest.fixture
def chart(qgis_app: Any) -> Any:
    from qparcelvigor.gui.timeseries_chart import TimeSeriesChart

    widget = TimeSeriesChart()
    widget.resize(400, 240)
    return widget


def render(widget: Any) -> Any:
    from qgis.PyQt.QtGui import QImage

    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image)
    return image


def series() -> list[Any]:
    from qparcelvigor.gui.timeseries_chart import Point

    return [
        Point(date(2025, 8, 1), 0.62),
        Point(date(2024, 6, 1), 0.81),
        Point(date(2025, 6, 1), 0.70),
    ]


def test_empty_chart_renders(chart: Any) -> None:
    chart.set_series([])
    assert not render(chart).isNull()


def test_chart_with_data_renders_and_sorts_points(chart: Any) -> None:
    chart.set_series(series(), title="770220000A0001")
    image = render(chart)
    assert not image.isNull()
    assert [point.day for point in chart.points()] == [
        date(2024, 6, 1),
        date(2025, 6, 1),
        date(2025, 8, 1),
    ]


def test_single_point_and_out_of_range_values_render(chart: Any) -> None:
    from qparcelvigor.gui.timeseries_chart import Point

    chart.set_series([Point(date(2025, 6, 1), -0.3)])
    render(chart)
    chart.set_series([Point(date(2025, 6, 1), 1.4), Point(date(2025, 6, 1), 0.5)])
    render(chart)


def test_points_are_placed_inside_the_plot_area(chart: Any) -> None:
    chart.set_series(series())
    area = chart.plot_rect()
    positions = chart.point_positions()
    assert positions[0].x() == pytest.approx(area.left())
    assert positions[-1].x() == pytest.approx(area.right())
    assert positions[0].y() == pytest.approx(area.bottom() - 0.81 * area.height())


def test_hover_finds_the_nearest_point(chart: Any) -> None:
    from qgis.PyQt.QtCore import QPointF

    from qparcelvigor.gui.timeseries_chart import nearest_point

    chart.set_series(series())
    positions = chart.point_positions()
    near_second = QPointF(positions[1].x() + 3, positions[1].y() - 3)
    assert nearest_point(positions, near_second) == 1
    assert nearest_point(positions, QPointF(-100, -100)) is None
    assert chart.tooltip_text(1) == "2025-06-01: NDVI 0.700"


def test_mouse_move_does_not_fail(chart: Any) -> None:
    from qgis.PyQt.QtCore import QPoint, QPointF, Qt
    from qgis.PyQt.QtGui import QMouseEvent
    from qgis.PyQt.QtWidgets import QApplication

    chart.set_series(series())
    target = chart.point_positions()[0]
    event = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(target),
        QPointF(chart.mapToGlobal(QPoint(int(target.x()), int(target.y())))),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(chart, event)
    assert chart._hovered == 0


def test_date_ticks_cover_the_range() -> None:
    from qparcelvigor.gui.timeseries_chart import date_ticks, x_fraction, y_fraction

    ticks = date_ticks(date(2024, 1, 1), date(2025, 1, 1))
    assert ticks[0] == date(2024, 1, 1) and ticks[-1] == date(2025, 1, 1)
    assert len(ticks) == 5
    assert date_ticks(date(2024, 1, 1), date(2024, 1, 1)) == [date(2024, 1, 1)]
    assert x_fraction(date(2024, 1, 1), date(2024, 1, 1), date(2024, 1, 1)) == 0.5
    assert (y_fraction(-1.0), y_fraction(0.5), y_fraction(2.0)) == (0.0, 0.5, 1.0)


def test_dock_without_connection_is_disabled_with_an_explanation(iface: Any) -> None:
    from qgis.core import QgsProviderRegistry

    from qparcelvigor.gui.dock_widget import ParcelVigorDockWidget

    metadata = QgsProviderRegistry.instance().providerMetadata("postgres")
    assert not metadata.connections(), "the test profile must start without connections"
    dock = ParcelVigorDockWidget(iface)
    assert not dock.runButton.isEnabled()
    assert not dock.connectionComboBox.isEnabled()
    assert not dock.cancelButton.isEnabled()
    assert dock.refreshButton.isEnabled()
    assert "No PostGIS connection" in dock.messageLabel.text()
    assert dock.runButton.text() == "&Run" and dock.cancelButton.text() == "&Cancel"


def test_dock_with_a_connection_is_enabled(iface: Any, qgis_connection: str) -> None:
    from qparcelvigor.gui.dock_widget import ParcelVigorDockWidget

    dock = ParcelVigorDockWidget(iface)
    assert dock.connectionComboBox.currentText() == qgis_connection
    assert dock.runButton.isEnabled()
    assert dock.messageLabel.isHidden()


def test_results_table_sorts_numerically(iface: Any, qgis_app: Any) -> None:
    from qgis.core import QgsFeature, QgsVectorLayer

    from qparcelvigor.gui.dock_widget import ParcelVigorDockWidget

    layer = QgsVectorLayer(
        "MultiPolygon?crs=EPSG:2154&field=parcel_id:integer&field=source_id:string"
        "&field=section_code:string&field=ndvi_previous:double&field=ndvi_season:double"
        "&field=ndvi_change_pct:double",
        "drops",
        "memory",
    )
    features = []
    for parcel_id, change in ((1, -9.5), (2, -40.25), (3, -100.0)):
        feature = QgsFeature(layer.fields())
        feature.setAttributes([parcel_id, f"P{parcel_id}", "0000A", 0.8, 0.5, change])
        features.append(feature)
    layer.dataProvider().addFeatures(features)

    dock = ParcelVigorDockWidget(iface)
    dock.populate_table(layer)

    table = dock.resultsTable
    assert table.rowCount() == 3
    assert [table.item(row, 4).text() for row in range(3)] == ["-100.0", "-40.2", "-9.5"]
    assert table.item(0, 0).text() == "P3"


def wait_until(condition: Any, timeout: float = 30.0) -> None:
    """Process Qt events until the condition holds, as the QGIS main loop would."""
    import time

    from qgis.PyQt.QtWidgets import QApplication

    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out waiting for a background task"
        QApplication.processEvents()
        time.sleep(0.01)


@pytest.mark.usefixtures("provider")
def test_dock_runs_the_detection_and_plots_the_selected_parcel(
    iface: Any, conn: Any, schema: str, qgis_connection: str
) -> None:
    from qgis.core import QgsProject

    from qparcelvigor.gui.dock_widget import ParcelVigorDockWidget
    from tests.integration.helpers import insert_reporting_dataset

    insert_reporting_dataset(conn)
    dock = ParcelVigorDockWidget(iface)
    dock.schemaLineEdit.setText(schema)
    dock.yearSpinBox.setValue(2025)
    dock.thresholdSpinBox.setValue(15.0)

    dock.run()
    assert dock.is_running() and dock.cancelButton.isEnabled()
    dock.run()  # ignored while a detection is in progress
    wait_until(lambda: not dock.is_running())

    assert dock.resultsTable.rowCount() == 2
    assert dock.progressBar.value() == 100
    layer = QgsProject.instance().mapLayer(dock._layer_id)
    assert layer is not None and layer.featureCount() == 2
    assert layer.name() == "Vigor drops 2025"

    dock.resultsTable.selectRow(0)
    assert layer.selectedFeatureCount() == 1
    wait_until(lambda: dock._series_task is None)
    assert len(dock.chart.points()) == 2
    assert dock.chart._title == dock.resultsTable.item(0, 0).text()

    dock.shutdown()
    QgsProject.instance().removeMapLayer(layer.id())


@pytest.mark.usefixtures("provider")
def test_dock_reports_a_failed_detection(iface: Any, qgis_connection: str) -> None:
    from qparcelvigor.gui.dock_widget import ParcelVigorDockWidget

    dock = ParcelVigorDockWidget(iface)
    dock.schemaLineEdit.setText("schema_that_does_not_exist")
    dock.run()
    wait_until(lambda: not dock.is_running())
    assert "failed" in dock.logTextEdit.toPlainText()
    assert dock.runButton.isEnabled()


def test_dock_without_provider_or_connection_explains_why(
    iface: Any, qgis_connection: str
) -> None:
    from qparcelvigor.gui.dock_widget import ParcelVigorDockWidget

    dock = ParcelVigorDockWidget(iface)
    dock.run()
    assert "not loaded" in dock.logTextEdit.toPlainText()
    assert not dock.is_running()

    dock.connectionComboBox.addItem("removed-meanwhile")
    dock.connectionComboBox.setCurrentText("removed-meanwhile")
    dock.run()
    assert "removed-meanwhile" in dock.logTextEdit.toPlainText()
