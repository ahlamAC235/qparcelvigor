# SPDX-License-Identifier: GPL-2.0-or-later
"""NDVI time series of one parcel, drawn with QPainter.

No plotting library: the chart needs axes, a grid, a line and a tooltip, which
QPainter does in a few dozen lines without adding a dependency to QGIS.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from qgis.PyQt.QtCore import QPointF, QRectF, Qt
from qgis.PyQt.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen
from qgis.PyQt.QtWidgets import QSizePolicy, QToolTip, QWidget

from ..compat import global_mouse_position, mouse_position

# NDVI axis: fixed bounds make two parcels comparable at a glance.
Y_MIN, Y_MAX, Y_STEP = 0.0, 1.0, 0.2
# Margins around the plot area, in pixels: left leaves room for labels.
MARGIN_LEFT, MARGIN_RIGHT, MARGIN_TOP, MARGIN_BOTTOM = 44, 12, 22, 26
HOVER_RADIUS = 10
# Dark green from the ColorBrewer PRGn scheme; readable on light and dark themes.
SERIES_COLOUR = QColor("#1b7837")


@dataclass(frozen=True)
class Point:
    """One observation: date and NDVI."""

    day: date
    ndvi: float


def x_fraction(day: date, first: date, last: date) -> float:
    """Horizontal position of a date between the first and last, in [0, 1].

    A single date sits in the middle.
    """
    span = (last - first).days
    return 0.5 if span == 0 else (day - first).days / span


def y_fraction(ndvi: float) -> float:
    """Vertical position of an NDVI value, 0 at the bottom, clamped to [0, 1]."""
    return min(max((ndvi - Y_MIN) / (Y_MAX - Y_MIN), 0.0), 1.0)


def date_ticks(first: date, last: date, count: int = 4) -> list[date]:
    """Evenly spaced dates for the horizontal axis, ends included.

    Args:
        first: First date of the series.
        last: Last date of the series.
        count: Number of intervals.

    Returns:
        Distinct dates, in order.
    """
    span = (last - first).days
    if span == 0:
        return [first]
    start = first.toordinal()
    ticks = [date.fromordinal(start + round(span * i / count)) for i in range(count + 1)]
    return sorted(set(ticks))


def nearest_point(
    positions: list[QPointF], cursor: QPointF, radius: float = HOVER_RADIUS
) -> int | None:
    """Index of the point closest to the cursor, if within the radius.

    Args:
        positions: Screen positions of the points.
        cursor: Mouse position.
        radius: Maximum distance in pixels.

    Returns:
        The index, or None.
    """
    best, best_distance = None, radius * radius
    for index, position in enumerate(positions):
        dx, dy = position.x() - cursor.x(), position.y() - cursor.y()
        distance = dx * dx + dy * dy
        if distance <= best_distance:
            best, best_distance = index, distance
    return best


class TimeSeriesChart(QWidget):
    """Line chart of NDVI over time with a hover tooltip."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create an empty chart.

        Args:
            parent: Parent widget.
        """
        super().__init__(parent)
        self._points: list[Point] = []
        self._title = ""
        self._empty_message = self.tr("Select a parcel to see its NDVI time series.")
        self._hovered: int | None = None
        self.setMouseTracking(True)
        self.setMinimumSize(280, 170)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName(self.tr("NDVI time series chart"))

    def set_series(self, points: list[Point], title: str = "", empty_message: str = "") -> None:
        """Replace the plotted data.

        Args:
            points: Observations; sorted by date here.
            title: Text drawn above the plot.
            empty_message: Text shown when there is no point.
        """
        self._points = sorted(points, key=lambda point: point.day)
        self._title = title
        if empty_message:
            self._empty_message = empty_message
        self._hovered = None
        self.setAccessibleDescription(
            self.tr("{count} observations").format(count=len(self._points))
        )
        self.update()

    def points(self) -> list[Point]:
        """Plotted observations, oldest first."""
        return list(self._points)

    def plot_rect(self) -> QRectF:
        """Area inside the axes, in widget coordinates."""
        return QRectF(
            MARGIN_LEFT,
            MARGIN_TOP,
            max(self.width() - MARGIN_LEFT - MARGIN_RIGHT, 1),
            max(self.height() - MARGIN_TOP - MARGIN_BOTTOM, 1),
        )

    def point_positions(self) -> list[QPointF]:
        """Screen position of every point."""
        if not self._points:
            return []
        area = self.plot_rect()
        first, last = self._points[0].day, self._points[-1].day
        return [
            QPointF(
                area.left() + x_fraction(point.day, first, last) * area.width(),
                area.bottom() - y_fraction(point.ndvi) * area.height(),
            )
            for point in self._points
        ]

    def paintEvent(self, event: Any) -> None:
        """Draw the chart."""
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            text_colour = self.palette().color(QPalette.ColorRole.WindowText)
            if not self._points:
                painter.setPen(text_colour)
                painter.drawText(
                    QRectF(self.rect()),
                    int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap),
                    self._empty_message,
                )
                return
            self._draw_grid(painter, text_colour)
            self._draw_series(painter)
            painter.setPen(text_colour)
            painter.drawText(
                QRectF(MARGIN_LEFT, 2, self.width() - MARGIN_LEFT, MARGIN_TOP - 4),
                int(Qt.AlignmentFlag.AlignLeft) | int(Qt.AlignmentFlag.AlignVCenter),
                self._title,
            )
        finally:
            painter.end()

    def _draw_grid(self, painter: QPainter, text_colour: QColor) -> None:
        area = self.plot_rect()
        grid_colour = QColor(text_colour)
        grid_colour.setAlpha(60)
        steps = round((Y_MAX - Y_MIN) / Y_STEP)
        for index in range(steps + 1):
            value = Y_MIN + index * Y_STEP
            y = area.bottom() - y_fraction(value) * area.height()
            painter.setPen(QPen(grid_colour, 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            painter.setPen(text_colour)
            painter.drawText(
                QRectF(0, y - 8, MARGIN_LEFT - 6, 16),
                int(Qt.AlignmentFlag.AlignRight) | int(Qt.AlignmentFlag.AlignVCenter),
                f"{value:.1f}",
            )
        first, last = self._points[0].day, self._points[-1].day
        for tick in date_ticks(first, last):
            x = area.left() + x_fraction(tick, first, last) * area.width()
            painter.setPen(QPen(grid_colour, 1, Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            painter.setPen(text_colour)
            painter.drawText(
                QRectF(x - 40, area.bottom() + 4, 80, MARGIN_BOTTOM - 6),
                int(Qt.AlignmentFlag.AlignHCenter) | int(Qt.AlignmentFlag.AlignTop),
                tick.strftime("%Y-%m"),
            )
        painter.setPen(QPen(text_colour, 1))
        painter.drawLine(area.bottomLeft(), area.bottomRight())
        painter.drawLine(area.bottomLeft(), area.topLeft())

    def _draw_series(self, painter: QPainter) -> None:
        positions = self.point_positions()
        path = QPainterPath(positions[0])
        for position in positions[1:]:
            path.lineTo(position)
        painter.setPen(QPen(SERIES_COLOUR, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setBrush(SERIES_COLOUR)
        for index, position in enumerate(positions):
            radius = 5.0 if index == self._hovered else 3.0
            painter.drawEllipse(position, radius, radius)

    def tooltip_text(self, index: int) -> str:
        """Tooltip of one point."""
        point = self._points[index]
        return self.tr("{day}: NDVI {value}").format(
            day=point.day.isoformat(), value=f"{point.ndvi:.3f}"
        )

    def mouseMoveEvent(self, event: Any) -> None:
        """Highlight the nearest point and show its value."""
        cursor = QPointF(mouse_position(event))
        hovered = nearest_point(self.point_positions(), cursor)
        if hovered != self._hovered:
            self._hovered = hovered
            self.update()
        if hovered is None:
            QToolTip.hideText()
        else:
            QToolTip.showText(global_mouse_position(event), self.tooltip_text(hovered), self)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: Any) -> None:
        """Clear the highlight when the mouse leaves."""
        self._hovered = None
        self.update()
        super().leaveEvent(event)
