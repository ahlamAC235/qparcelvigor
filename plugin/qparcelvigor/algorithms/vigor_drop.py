# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing algorithm: parcels whose seasonal NDVI dropped."""

from __future__ import annotations

from typing import Any

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingOutputNumber,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterNumber,
    QgsProcessingUtils,
)
from qgis.PyQt.QtCore import QDate

from .. import compat
from ..dependencies import REPORT_REQUIREMENTS
from ..resources import STYLE_PATH
from .base import ParcelVigorAlgorithm, database_failure, forward_logs

# Output fields, in order, with their portable type.
OUTPUT_FIELDS = (
    ("parcel_id", "long"),
    ("source_id", "string"),
    ("commune_code", "string"),
    ("section_code", "string"),
    ("year", "int"),
    ("ndvi_previous", "double"),
    ("ndvi_season", "double"),
    ("ndvi_change", "double"),
    ("ndvi_change_pct", "double"),
    ("area_m2", "double"),
)


def default_reference_year() -> int:
    """Most recent year whose April-September season is over."""
    today = QDate.currentDate()
    return today.year() if today.month() >= 10 else today.year() - 1


class VigorDropAlgorithm(ParcelVigorAlgorithm):
    """Polygon layer of the parcels whose seasonal NDVI fell below a threshold."""

    YEAR = "YEAR"
    THRESHOLD = "THRESHOLD"
    OUTPUT = "OUTPUT"
    COUNT = "COUNT"

    def __init__(self) -> None:
        """Create the algorithm."""
        super().__init__()
        self._output_id: str | None = None
        self._count = 0

    def name(self) -> str:
        """Identifier used in scripts: ``parcelvigor:vigor_drop``."""
        return "vigor_drop"

    def displayName(self) -> str:
        """Name shown in the toolbox."""
        return self.tr("Detect vigor drops")

    def shortHelpString(self) -> str:
        """Help shown next to the parameters."""
        return self.tr(
            "Compares the seasonal NDVI (median from April to September) of the reference "
            "year with the previous year, and returns the parcels whose NDVI fell by more "
            "than the threshold, in percent of the previous year.\n\n"
            "The output layer has both seasonal values, the absolute change and the relative "
            "change, and is styled from small to large drops with a colour-blind-safe "
            "palette.\n\n"
            "Run 'Compute NDVI for parcels' first, over both seasons."
        )

    def initAlgorithm(self, configuration: dict[str, Any] | None = None) -> None:
        """Declare the parameters and outputs."""
        self.add_database_parameters()
        self.addParameter(
            QgsProcessingParameterNumber(
                self.YEAR,
                self.tr("Reference year"),
                QgsProcessingParameterNumber.Integer,
                defaultValue=default_reference_year(),
                minValue=2016,
                maxValue=2100,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.THRESHOLD,
                self.tr("Minimum drop (%)"),
                QgsProcessingParameterNumber.Double,
                defaultValue=15.0,
                minValue=0.1,
                maxValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT, self.tr("Vigor drops"), QgsProcessing.TypeVectorPolygon
            )
        )
        self.addOutput(QgsProcessingOutputNumber(self.COUNT, self.tr("Number of parcels")))

    def processAlgorithm(
        self,
        parameters: dict[str, Any],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> dict[str, Any]:
        """Query the drops and write them to the output layer."""
        self.require(REPORT_REQUIREMENTS)
        settings = self.settings(parameters, context)
        year = self.parameterAsInt(parameters, self.YEAR, context)
        threshold = self.parameterAsDouble(parameters, self.THRESHOLD, context)
        drops, geometries = self._query(settings, year, threshold, feedback)

        fields = QgsFields()
        for name, kind in OUTPUT_FIELDS:
            fields.append(compat.field(name, kind))
        sink, self._output_id = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            Qgis.WkbType.MultiPolygon,
            QgsCoordinateReferenceSystem("EPSG:2154"),
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))

        for index, drop in enumerate(drops):
            if feedback.isCanceled():
                break
            sink.addFeature(self._feature(fields, drop, geometries), QgsFeatureSink.FastInsert)
            feedback.setProgress(100.0 * (index + 1) / len(drops))
        feedback.pushInfo(
            self.tr(
                "{count} parcels lost more than {threshold} % between {previous} and {year}."
            ).format(count=len(drops), threshold=threshold, previous=year - 1, year=year)
        )
        self._count = len(drops)
        return {self.OUTPUT: self._output_id, self.COUNT: self._count}

    def _query(
        self, settings: Any, year: int, threshold: float, feedback: QgsProcessingFeedback
    ) -> tuple[list[Any], dict[int, bytes]]:
        from psycopg import Error as PsycopgError

        from parcelvigor import report
        from parcelvigor.db import connect
        from parcelvigor.errors import ParcelVigorError

        try:
            with forward_logs(feedback), connect(settings) as conn:
                drops = report.vigor_drops(conn, settings.db_schema, year, threshold)
                ids = [drop.parcel_id for drop in drops]
                geometries = report.parcel_geometries_wkb(conn, settings.db_schema, ids)
        except (ParcelVigorError, PsycopgError) as exc:
            raise database_failure(exc, self.connection_name) from exc
        return drops, geometries

    @staticmethod
    def _feature(fields: QgsFields, drop: Any, geometries: dict[int, bytes]) -> QgsFeature:
        feature = QgsFeature(fields)
        feature.setAttributes([getattr(drop, name) for name, _ in OUTPUT_FIELDS])
        geometry = QgsGeometry()
        geometry.fromWkb(geometries.get(drop.parcel_id, b""))
        feature.setGeometry(geometry)
        return feature

    def postProcessAlgorithm(
        self, context: QgsProcessingContext, feedback: QgsProcessingFeedback
    ) -> dict[str, Any]:
        """Apply the bundled style once the layer exists."""
        layer = (
            QgsProcessingUtils.mapLayerFromString(self._output_id, context)
            if self._output_id
            else None
        )
        if layer is not None:
            layer.loadNamedStyle(str(STYLE_PATH))
            layer.triggerRepaint()
        # The results returned here replace those of processAlgorithm.
        return {self.OUTPUT: self._output_id, self.COUNT: self._count}
