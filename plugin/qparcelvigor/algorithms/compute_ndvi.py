# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing algorithm: compute NDVI statistics for the parcels."""

from __future__ import annotations

from datetime import date
from typing import Any

from qgis.core import (
    Qgis,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsProcessing,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingOutputNumber,
    QgsProcessingParameterDateTime,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
)
from qgis.PyQt.QtCore import QDate, QDateTime

from .. import compat
from ..dependencies import PIPELINE_REQUIREMENTS
from .base import ParcelVigorAlgorithm, database_failure, forward_logs


class ComputeNdviAlgorithm(ParcelVigorAlgorithm):
    """Search Sentinel-2 scenes and store per-parcel NDVI statistics."""

    START_DATE = "START_DATE"
    END_DATE = "END_DATE"
    MAX_CLOUD = "MAX_CLOUD"
    COMMUNE = "COMMUNE"
    OUTPUT = "OUTPUT"
    SCENES = "SCENES"
    PARCELS = "PARCELS"
    OBSERVATIONS = "OBSERVATIONS"

    def name(self) -> str:
        """Identifier used in scripts: ``parcelvigor:compute_ndvi``."""
        return "compute_ndvi"

    def displayName(self) -> str:
        """Name shown in the toolbox."""
        return self.tr("Compute NDVI for parcels")

    def shortHelpString(self) -> str:
        """Help shown next to the parameters."""
        return self.tr(
            "Searches the Sentinel-2 L2A scenes covering the parcels between the two dates, "
            "masks clouds, shadows and snow with the scene classification layer, and stores "
            "the mean, median and standard deviation of NDVI for every parcel and scene in "
            "the ndvi_observations table.\n\n"
            "Running it again over the same dates updates the rows in place, so it is safe "
            "to repeat. Cancelling keeps the scenes already processed.\n\n"
            "Maximum cloud cover filters whole scenes (catalogue value, in percent). "
            "Leave the commune code empty to process every parcel of the schema."
        )

    def initAlgorithm(self, configuration: dict[str, Any] | None = None) -> None:
        """Declare the parameters and outputs."""
        self.add_database_parameters()
        today = QDate.currentDate()
        self.addParameter(
            QgsProcessingParameterDateTime(
                self.START_DATE,
                self.tr("Start date"),
                QgsProcessingParameterDateTime.Date,
                defaultValue=QDateTime(QDate(today.year(), 4, 1).addYears(-1).startOfDay()),
            )
        )
        self.addParameter(
            QgsProcessingParameterDateTime(
                self.END_DATE,
                self.tr("End date"),
                QgsProcessingParameterDateTime.Date,
                defaultValue=QDateTime(today.startOfDay()),
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.MAX_CLOUD,
                self.tr("Maximum cloud cover (%)"),
                QgsProcessingParameterNumber.Double,
                defaultValue=40.0,
                minValue=0.0,
                maxValue=100.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.COMMUNE, self.tr("Commune code (INSEE)"), optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT, self.tr("Summary"), QgsProcessing.TypeVector
            )
        )
        self.addOutput(QgsProcessingOutputNumber(self.SCENES, self.tr("Scenes processed")))
        self.addOutput(QgsProcessingOutputNumber(self.PARCELS, self.tr("Parcels measured")))
        self.addOutput(
            QgsProcessingOutputNumber(self.OBSERVATIONS, self.tr("Observations written"))
        )

    def _dates(
        self, parameters: dict[str, Any], context: QgsProcessingContext
    ) -> tuple[date, date]:
        start = self.parameterAsDateTime(parameters, self.START_DATE, context).date()
        end = self.parameterAsDateTime(parameters, self.END_DATE, context).date()
        if not start.isValid() or not end.isValid():
            raise QgsProcessingException(self.tr("Both dates are required."))
        if end < start:
            raise QgsProcessingException(self.tr("The end date is before the start date."))
        return start.toPyDate(), end.toPyDate()

    def _commune(self, parameters: dict[str, Any], context: QgsProcessingContext) -> str | None:
        from parcelvigor.config import validate_commune_code
        from parcelvigor.errors import ConfigurationError

        code = self.parameterAsString(parameters, self.COMMUNE, context).strip().upper()
        if not code:
            return None
        try:
            return validate_commune_code(code)
        except ConfigurationError as exc:
            raise QgsProcessingException(str(exc)) from exc

    def processAlgorithm(
        self,
        parameters: dict[str, Any],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> dict[str, Any]:
        """Run the pipeline and write the summary table."""
        self.require(PIPELINE_REQUIREMENTS)
        settings = self.settings(parameters, context).replace(
            max_cloud=self.parameterAsDouble(parameters, self.MAX_CLOUD, context)
        )
        start, end = self._dates(parameters, context)
        commune = self._commune(parameters, context)
        report = self._run_pipeline(settings, start, end, commune, feedback)
        return self._write_summary(parameters, context, report)

    def _run_pipeline(
        self,
        settings: Any,
        start: date,
        end: date,
        commune: str | None,
        feedback: QgsProcessingFeedback,
    ) -> Any:
        from parcelvigor import pipeline
        from parcelvigor.db import connect
        from parcelvigor.errors import ParcelVigorError, PipelineCancelledError

        def on_progress(fraction: float, message: str) -> None:
            feedback.setProgress(100.0 * fraction)
            feedback.setProgressText(message)

        try:
            with forward_logs(feedback), connect(settings) as conn:
                return pipeline.run(
                    conn,
                    settings,
                    start,
                    end,
                    commune_code=commune,
                    on_progress=on_progress,
                    is_cancelled=feedback.isCanceled,
                )
        except PipelineCancelledError as exc:
            feedback.pushWarning(
                self.tr("Cancelled. Scenes processed before the cancellation are kept.")
            )
            return exc.partial_report or pipeline.PipelineReport()
        except ParcelVigorError as exc:
            raise database_failure(exc, self.connection_name) from exc

    def _write_summary(
        self, parameters: dict[str, Any], context: QgsProcessingContext, report: Any
    ) -> dict[str, Any]:
        fields = QgsFields()
        for name in ("scenes_found", "scenes_processed", "parcels", "observations"):
            fields.append(compat.field(name, "int"))
        sink, sink_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields, Qgis.WkbType.NoGeometry
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))
        feature = QgsFeature(fields)
        feature.setAttributes(
            [
                report.scenes_found,
                report.scenes_processed,
                report.parcels_measured,
                report.observations_written,
            ]
        )
        sink.addFeature(feature, QgsFeatureSink.FastInsert)
        return {
            self.OUTPUT: sink_id,
            self.SCENES: report.scenes_processed,
            self.PARCELS: report.parcels_measured,
            self.OBSERVATIONS: report.observations_written,
        }
