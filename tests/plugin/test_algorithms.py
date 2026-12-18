# SPDX-License-Identifier: GPL-2.0-or-later
"""Running both algorithms end to end against the test database."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import psycopg
import pytest

from parcelvigor import pipeline
from parcelvigor.cadastre import load_parcels
from tests.integration.helpers import insert_reporting_dataset
from tests.integration.test_pipeline import recorded_scenes
from tests.synthetic import with_local_assets, write_scene


def recording_feedback() -> Any:
    """Feedback keeping the error messages, so a failure says why."""
    from qgis.core import QgsProcessingFeedback

    class RecordingFeedback(QgsProcessingFeedback):
        def __init__(self) -> None:
            super().__init__()
            self.errors: list[str] = []

        def reportError(self, error: str, fatalError: bool = False) -> None:  # noqa: N802, N803
            self.errors.append(error)
            super().reportError(error, fatalError)

    return RecordingFeedback()


def run_algorithm(
    algorithm_id: str, parameters: dict[str, Any], *, expect_success: bool = True
) -> tuple[dict[str, Any], Any, list[str]]:
    from qgis.core import QgsApplication, QgsProcessingContext

    algorithm = QgsApplication.processingRegistry().createAlgorithmById(algorithm_id)
    context = QgsProcessingContext()
    feedback = recording_feedback()
    results, ok = algorithm.run(parameters, context, feedback)
    assert ok == expect_success, feedback.errors
    return results, context, feedback.errors


@pytest.mark.usefixtures("provider")
def test_vigor_drop_returns_a_styled_polygon_layer(
    conn: psycopg.Connection[Any], schema: str, qgis_connection: str
) -> None:
    from qgis.core import QgsProcessingUtils

    ids = insert_reporting_dataset(conn)
    results, context, _ = run_algorithm(
        "parcelvigor:vigor_drop",
        {
            "CONNECTION": qgis_connection,
            "SCHEMA": schema,
            "YEAR": 2025,
            "THRESHOLD": 15.0,
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
    )

    assert results["COUNT"] == 2
    layer = QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context)
    assert layer.crs().authid() == "EPSG:2154"
    assert layer.featureCount() == 2
    rows = sorted(
        (feature["parcel_id"], feature["ndvi_change_pct"]) for feature in layer.getFeatures()
    )
    assert rows == sorted([(ids["P1"], pytest.approx(-22.5)), (ids["P5"], -25.0)])
    feature = next(layer.getFeatures())
    assert feature.geometry().area() == pytest.approx(10_000.0)
    assert layer.renderer().type() == "graduatedSymbol"
    assert layer.renderer().classAttribute() == "ndvi_change_pct"


@pytest.mark.usefixtures("provider")
def test_compute_ndvi_writes_observations_and_a_summary(
    conn: psycopg.Connection[Any],
    schema: str,
    qgis_connection: str,
    test_data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from qgis.core import QgsProcessingUtils

    load_parcels(conn, test_data / "parcels_77022_sample.geojson", "77022", schema=schema)
    extent = pipeline._union_bounds(pipeline.parcel_geometries(conn, schema, 32631, None))
    scene = with_local_assets(
        recorded_scenes(test_data)[0], write_scene(tmp_path, extent, 1000, 3000)
    )
    # The algorithm must not reach the network: the STAC search is replaced.
    monkeypatch.setattr(
        pipeline, "default_scene_source", lambda settings: lambda *arguments: [scene]
    )

    results, context, _ = run_algorithm(
        "parcelvigor:compute_ndvi",
        {
            "CONNECTION": qgis_connection,
            "SCHEMA": schema,
            "START_DATE": "2025-06-01",
            "END_DATE": "2025-06-30",
            "MAX_CLOUD": 30,
            "COMMUNE": "77022",
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
    )

    assert (results["SCENES"], results["PARCELS"], results["OBSERVATIONS"]) == (1, 7, 7)
    summary = QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context)
    assert next(summary.getFeatures()).attributes() == [1, 1, 7, 7]
    row = conn.execute("SELECT count(*), min(ndvi_median) FROM ndvi_observations").fetchone()
    assert row is not None
    assert row[0] == 7 and row[1] == pytest.approx(0.5)


@pytest.mark.usefixtures("provider")
def test_unknown_connection_fails_with_a_clear_message() -> None:
    _, _, errors = run_algorithm(
        "parcelvigor:vigor_drop",
        {
            "CONNECTION": "does-not-exist",
            "SCHEMA": "parcelvigor",
            "YEAR": 2025,
            "THRESHOLD": 15,
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
        expect_success=False,
    )
    assert any("does-not-exist" in error for error in errors)


@pytest.mark.usefixtures("provider")
def test_invalid_commune_is_refused(qgis_connection: str, schema: str) -> None:
    _, _, errors = run_algorithm(
        "parcelvigor:compute_ndvi",
        {
            "CONNECTION": qgis_connection,
            "SCHEMA": schema,
            "START_DATE": date(2025, 6, 1).isoformat(),
            "END_DATE": date(2025, 6, 30).isoformat(),
            "COMMUNE": "7702",
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
        expect_success=False,
    )
    assert any("7702" in error for error in errors)
